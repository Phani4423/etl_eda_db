
from rest_framework import serializers
from .models import UploadedFile, WebhookLog


class FileUploadSerializer(serializers.Serializer):
    """
    Serializer for file upload ETL.
    - file: uploaded file (CSV / Excel)
    """
    file = serializers.FileField()


class MultiFileUploadSerializer(serializers.Serializer):
    """
    Serializer for multi-file upload ETL.
    - files: list of uploaded files (CSV / JSON / XML / Excel)
    Each file is processed independently with unique file_id and table_name.
    """
    files = serializers.ListField(
        child=serializers.FileField(),
        allow_empty=False,
        help_text="List of files to upload (CSV, JSON, XML, Excel)"
    )


class SwaggerFileUploadSerializer(serializers.Serializer):
    """
    Swagger-only serializer for file upload documentation.
    This avoids schema generation issues with ListField(FileField()).
    Used only for OpenAPI documentation, not for actual request processing.
    """
    file = serializers.FileField(
        help_text="Single file to upload (CSV, Excel)",
        required=False
    )
    files = serializers.CharField(
        help_text="Multiple files to upload (use files[] parameter in form-data)",
        required=False
    )
    table_name = serializers.CharField(
        help_text="Optional table name for single file upload",
        required=False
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
