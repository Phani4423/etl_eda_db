
from rest_framework import serializers
from .models import UploadedFile, WebhookLog


class FileUploadSerializer(serializers.Serializer):
    """
    Serializer for single file upload ETL.
    - file: uploaded file (CSV, XLSX, XLS)
    - table_name: optional target table name
    """
    file = serializers.FileField()
    table_name = serializers.CharField(required=False, allow_blank=True)


class ZipFileUploadSerializer(serializers.Serializer):
    """
    Serializer for ZIP file upload ETL.
    - file: uploaded ZIP file containing CSV/Excel files
    """
    file = serializers.FileField()


class SwaggerFileUploadSerializer(serializers.Serializer):
    """
    Swagger-only serializer for ZIP file upload documentation.
    Used only for OpenAPI documentation, not for actual request processing.
    """
    file = serializers.FileField(
        help_text="ZIP file to upload (containing CSV/Excel files)",
        required=True
    )
    





class UploadedFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UploadedFile
        fields = ("id", "filename", "uploaded_at", "table_name", "user")


class PermissionAssignmentSerializer(serializers.Serializer):
    """
    Serializer for assigning permissions to a user.
    - user_id: ID of the user to assign permissions to
    - can_upload: boolean for upload permission
    - can_read: boolean for read permission
    - can_delete: boolean for delete permission
    - can_read_all_files: boolean for read all files permission
    - can_add_user: boolean for add user permission
    - can_delete_user: boolean for delete user permission
    - can_set_permissions: boolean for set permissions permission
    """
    user_id = serializers.IntegerField()
    can_upload = serializers.BooleanField(default=False)
    can_read = serializers.BooleanField(default=False)
    can_delete = serializers.BooleanField(default=False)
    can_read_all_files = serializers.BooleanField(default=False)
    can_add_user = serializers.BooleanField(default=False)
    can_delete_user = serializers.BooleanField(default=False)
    can_set_permissions = serializers.BooleanField(default=False)


class WebhookSerializer(serializers.Serializer):
    """
    Serializer for webhook API POST requests.
    - source: 'file_upload'
    - file: required for file_upload
    - table_name: optional for file_upload
    """
    source = serializers.ChoiceField(choices=[('file_upload', 'File Upload')])
    file = serializers.FileField(required=False)
    table_name = serializers.CharField(required=False, allow_blank=True)


class WebhookLogSerializer(serializers.ModelSerializer):
    """
    Serializer for WebhookLog model to display stored details.
    """
    user = serializers.StringRelatedField()  # Display username instead of ID

    class Meta:
        model = WebhookLog
        fields = ('id', 'file_name', 'file_id', 'time', 'date', 'user', 'source', 'file_size', 'file_type', 'table_name', 'count', 'task_id', 'status', 'file_path', 'created_at')
