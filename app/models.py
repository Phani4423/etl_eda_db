# Correct import order
from django.db import models
from django.contrib import admin
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.utils import timezone


# Log model for file update actions
class FileUpdateLog(models.Model):
    organization = models.ForeignKey("Organization", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    filename = models.CharField(max_length=255)
    updated_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.filename} updated by {self.user.username} in {self.organization.name} at {self.updated_at}"


class FileUpdateLogAdmin(admin.ModelAdmin):
    list_display = ("filename", "user", "organization", "updated_at")
    search_fields = ("filename", "user__username", "organization__name")


# Organization model
class Organization(models.Model):
    name = models.CharField(max_length=255, unique=True)
    location = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


# Custom User model for authentication (all users are 'admin' role, but permissions are in Policy)
class User(AbstractUser):
    organizations = models.ManyToManyField(
        Organization,
        related_name='users',
        blank=True,
        help_text="Organizations this user belongs to"
    )
    role = models.CharField(
        max_length=32, default="admin"
    )  # All users are 'admin' for this scenario
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        self.is_staff = True
        self.is_superuser = True
        super().save(*args, **kwargs)

    def get_organization_names(self):
        """Get list of organization names for this user"""
        return list(self.organizations.values_list('name', flat=True))

    def __str__(self):
        orgs = self.get_organization_names()
        org_str = f" ({', '.join(orgs)})" if orgs else ""
        return f"{self.username}{org_str}"


# Policy model for ABAC
class Policy(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, unique=True)
    can_upload = models.BooleanField(default=False)
    can_read = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)
    can_read_all_files = models.BooleanField(
        default=False, help_text="User can read all uploaded files in the database."
    )
    # Manager-specific permissions
    can_add_user = models.BooleanField(
        default=False, help_text="User can add new users (manager action)"
    )
    can_delete_user = models.BooleanField(
        default=False, help_text="User can delete users (manager action)"
    )
    can_set_permissions = models.BooleanField(
        default=False, help_text="User can set user permissions (manager action)"
    )
    # Add more permissions as needed

    def __str__(self):
        return f"Policy for {self.user.username} (upload: {self.can_upload}, read: {self.can_read}, delete: {self.can_delete})"


# UploadedFile model for tracking user uploads
class UploadedFile(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('WAITING_FOR_CONFIRMATION', 'Waiting for Confirmation'),
        ('PROMOTED', 'Promoted'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    filename = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    table_name = models.CharField(max_length=255, blank=True, null=True)
    rows_added = models.IntegerField(default=0)
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='PENDING')
    validation_result = models.CharField(max_length=50, blank=True, null=True)  # 'passed', 'failed', etc.
    completed_at = models.DateTimeField(blank=True, null=True)  # When TEMP_COMPLETED
    promoted_at = models.DateTimeField(blank=True, null=True)  # When promoted to MAIN
    # Add more fields as needed (e.g., file_format, status, etc.)

    def __str__(self):
        return f"{self.filename} uploaded by {self.user.username}"


# FileDetails model for storing detailed file information uploaded by user
class FileDetails(models.Model):
    file_id = models.CharField(max_length=255, unique=True)  # Same as WebhookLog file_id
    filename = models.CharField(max_length=255)
    table_name = models.CharField(max_length=255, blank=True, null=True)
    file_size = models.PositiveIntegerField()  # File size in bytes
    file_type = models.CharField(max_length=255)  # File extension or type
    temp_path = models.CharField(max_length=500)  # Temporary file path
    source = models.CharField(max_length=50, default='file_upload')  # 'file_upload'
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, default='stored')  # 'stored', 'processing', 'processed', 'failed'

    def __str__(self):
        return f"File details for {self.filename} by {self.user.username}"


# WebhookLog model for logging webhook details before Celery tasks
class WebhookLog(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('WAITING_FOR_CONFIRMATION', 'Waiting for Confirmation'),
        ('failed', 'Failed'),
        ('failed_parsing', 'Failed Parsing'),
        ('failed_validation', 'Failed Validation'),
        ('permission_denied', 'Permission Denied'),
    ]

    STAGE_CHOICES = [
        ('etl', 'ETL'),
        ('pre_validation', 'Pre Validation'),
        ('validation', 'Validation'),
        ('completed', 'Completed'),
    ]

    file_name = models.CharField(max_length=255)
    file_id = models.CharField(max_length=255, unique=True)  # Generated unique ID
    time = models.TimeField(auto_now_add=True)
    date = models.DateField(auto_now_add=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source = models.CharField(max_length=50)  # 'file_upload' or 'random_users'
    file_size = models.PositiveIntegerField(blank=True, null=True)  # File size in bytes
    file_type = models.CharField(max_length=255, blank=True, null=True)  # File extension or type
    table_name = models.CharField(max_length=255, blank=True, null=True)  # Target table name
    count = models.PositiveIntegerField(blank=True, null=True)  # For random_users, number of users to fetch
    task_id = models.CharField(max_length=255, blank=True, null=True)  # Celery task ID for tracking
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='pending')  # Task status
    stage = models.CharField(max_length=20, choices=STAGE_CHOICES, default='etl')  # Webhook stage
    file_path = models.CharField(max_length=500, blank=True, null=True)  # Path to stored file for file_upload
    parent_webhook = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True)  # Link to ETL webhook for validation stage
    validation_errors = models.JSONField(blank=True, null=True)  # Store validation errors as JSON
    database = models.CharField(max_length=255, blank=True, null=True)  # Database name (e.g., 'new_etl_db')
    row_count = models.PositiveIntegerField(blank=True, null=True)  # Number of rows in the data
    metadata = models.JSONField(blank=True, null=True)  # Additional metadata like columns, dtypes, created_at
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Webhook log for {self.file_name} by {self.user.username} from {self.source}"


# Register models in admin
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin


class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "location")
    search_fields = ("name", "location")


class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (
        (None, {"fields": ("organizations", "role")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (None, {"fields": ("email", "organizations", "role")}),
    )
    list_display = BaseUserAdmin.list_display + (
        "get_organization_names",
        "role",
    )
    list_filter = BaseUserAdmin.list_filter + (
        "organizations",
        "role",
    )


class PolicyAdmin(admin.ModelAdmin):
    list_display = ("user", "can_upload", "can_read", "can_delete")
    search_fields = ("user__username",)


class UploadedFileAdmin(admin.ModelAdmin):
    list_display = ("filename", "user", "uploaded_at", "table_name")
    search_fields = ("filename", "user__username", "table_name")


class FileDetailsAdmin(admin.ModelAdmin):
    list_display = ("filename", "file_id", "user", "file_size", "file_type", "uploaded_at")
    search_fields = ("filename", "user__username", "file_id")


class WebhookLogAdmin(admin.ModelAdmin):
    list_display = ("file_name", "file_id", "user", "source", "date", "time")
    search_fields = ("file_name", "user__username", "source")
