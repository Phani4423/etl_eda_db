from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.authtoken.models import Token
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.renderers import JSONRenderer, BrowsableAPIRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.urls import reverse
from django.contrib.auth import get_user_model
from celery.result import AsyncResult

from .models import UploadedFile, FileDetails, WebhookLog, Policy
from .abac import validate_permissions
from .serializers import (
    ZipFileUploadSerializer,
    UploadedFileSerializer,
    WebhookSerializer,
    WebhookLogSerializer,
)
from .serializers_auth import LoginSerializer, UserCreateSerializer

import pandas as pd
import numpy as np
import io
from datetime import datetime
import requests
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
import uuid


# List all uploaded files for users with read permission
class UploadedFileListAPIView(generics.ListAPIView):

    permission_classes = [IsAuthenticated]
    serializer_class = UploadedFileSerializer

    def get_queryset(self):
        user = self.request.user

        if not validate_permissions(user, "read"):
            return UploadedFile.objects.none()

        # Filter files by user's organizations if user has organizations
        queryset = UploadedFile.objects.all()
        if user.organizations.exists():
            queryset = queryset.filter(
                user__organizations__in=user.organizations.all()
            ).distinct()

        return queryset

    def get(self, request, *args, **kwargs):
        user = request.user

        if not validate_permissions(user, "read"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        queryset = self.get_queryset()
        files = queryset.values(
            "id",
            "filename",
            "uploaded_at",
            "table_name",
            "rows_added",
            "status",
            "user__username",
            "user__organizations__name",
        )
        return Response(list(files))


# Utility to get allowed features for a role
def get_allowed_features(user):
    features = []
    if validate_permissions(user, "upload"):
        features.append("upload_file")
    if validate_permissions(user, "read"):
        features.append("uploaded_files")
        features.append("database_records")
    if validate_permissions(user, "read_all_files"):
        features.append("uploaded_files_all")
    if validate_permissions(user, "add_user"):
        features.append("user_management")
    if validate_permissions(user, "set_permissions"):
        features.append("permission_management")
    return features


# /me/ endpoint
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from rest_framework.response import Response
from rest_framework.views import APIView


class MeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Get current user info and allowed features."
    )
    def get(self, request):
        user = request.user
        features = get_allowed_features(user)
        return Response(
            {"username": user.username, "role": user.role, "features": features}
        )


class UserFeaturesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Get allowed features for the current user."
    )
    def get(self, request):
        user = request.user
        features = get_allowed_features(user)
        return Response({
            "user": user.username,
            "allowed_features": features
        })


# Only keep AllowAny import
from rest_framework.permissions import AllowAny

# ABAC import
from .abac import validate_permissions
from .serializers_auth import LoginSerializer, UserCreateSerializer

# ========== User Login =============

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

@method_decorator(csrf_exempt, name='dispatch')
class LoginAPIView(APIView):
    permission_classes = [AllowAny]

    @swagger_auto_schema(request_body=LoginSerializer)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            email = serializer.validated_data["email"]
            password = serializer.validated_data["password"]

            from django.contrib.auth import authenticate, get_user_model
            from rest_framework.authtoken.models import Token

            User = get_user_model()
            try:
                user_obj = User.objects.get(email=email)
                user = authenticate(username=user_obj.username, password=password)
                if user:
                    token, _ = Token.objects.get_or_create(user=user)
                    return Response(
                        {"token": token.key, "username": user.username, "email": user.email, "role": user.role},
                        status=status.HTTP_201_CREATED
                    )
                else:
                    return Response({"error": "Invalid credentials"}, status=400)
            except User.DoesNotExist:
                return Response({"error": "Invalid credentials"}, status=400)
        return Response(serializer.errors, status=400)


from celery.result import AsyncResult
from rest_framework.views import APIView


from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.renderers import JSONRenderer, BrowsableAPIRenderer
from rest_framework.response import Response

from .serializers import (
    ZipFileUploadSerializer,
    WebhookSerializer,
    WebhookLogSerializer,
)
from .models import WebhookLog

import pandas as pd
import numpy as np
import io
from datetime import datetime
import requests
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError


class TaskStatusAPIView(APIView):
    def get(self, request, task_id):
        from data.celery import app  # Import your Celery app

        result = AsyncResult(task_id, app=app)
        response = {
            "task_id": task_id,
            "status": result.status,
        }
        if result.status == "SUCCESS":
            try:
                response["result"] = result.get(timeout=1)
            except Exception as e:
                response["result"] = str(e)
        else:
            response["result"] = None
        return Response(response)


# MySQL connection (change if your credentials are different)
DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
engine = create_engine(DB_URL, echo=False, future=True)

# SQLAlchemy engine for etl_main_db
ETL_MAIN_DB_URL = "mysql+pymysql://root:root@localhost:3306/etl_main_db"
etl_main_engine = create_engine(ETL_MAIN_DB_URL, echo=False, future=True)


#   EXTRACT (from FILE)
def load_file_to_dataframe(django_file):

    content = django_file.read()  # bytes

    parsers = [
        ("csv", lambda c: pd.read_csv(io.BytesIO(c))),
        ("json", lambda c: pd.read_json(io.BytesIO(c))),
        ("xml", lambda c: pd.read_xml(io.BytesIO(c))),
    ]

    last_error = None
    for fmt, parser in parsers:
        try:
            df = parser(content)

            #  small TRANSFORM step: add uploaded_at metadata
            df["uploaded_at"] = datetime.utcnow()
            return df, fmt
        except Exception as e:
            last_error = e
            continue

    # Try Excel with different engines
    excel_engines = ['openpyxl', 'xlrd']
    for engine in excel_engines:
        try:
            df = pd.read_excel(io.BytesIO(content), engine=engine)
            df["uploaded_at"] = datetime.utcnow()
            return df, "excel"
        except Exception as e:
            last_error = e
            continue

    raise ValueError(f"Unsupported or unreadable file format. Last error: {last_error}")

    #   LOAD (common for all)

    if df.empty:
        raise ValueError("File contains no data")

    df.to_sql(table_name, engine, if_exists="append", index=False)


#   VIEW 1: FILE → ETL → MySQL (ZIP-ONLY UPLOAD)
@method_decorator(csrf_exempt, name='dispatch')
class FileUploadAPIView(generics.GenericAPIView):

    permission_classes = [IsAuthenticated]
    serializer_class = ZipFileUploadSerializer
    parser_classes = (MultiPartParser, FormParser)
    renderer_classes = (JSONRenderer, BrowsableAPIRenderer)

    @swagger_auto_schema(
        operation_description=(
            "Upload a ZIP file for ETL processing. "
            "Use multipart/form-data. "
            "The ZIP file should contain CSV/Excel files."
        ),
        manual_parameters=[
            openapi.Parameter(
                name="file",
                in_=openapi.IN_FORM,
                type=openapi.TYPE_FILE,
                description="Upload a ZIP file containing CSV/Excel files.",
                required=True,
            )
        ],
        consumes=["multipart/form-data"],
    )
    def post(self, request, *args, **kwargs):
        user = request.user

        # ABAC permission check
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Serializer validation
        serializer = ZipFileUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        django_file = serializer.validated_data["file"]

        try:
            from .services import FileService

            result = FileService.process_zip_upload(
                user=user,
                zip_file=django_file
            )

            # For successful files, trigger processing via ProcessWebhookAPIView
            for file_result in result["files"]:
                if file_result.get("file_id") and file_result.get("status") == "accepted":
                    try:
                        # Call ProcessWebhookAPIView.trigger_processing to start Celery task
                        task, processing_data = ProcessWebhookAPIView.trigger_processing(file_result["file_id"])
                        file_result["task_id"] = processing_data.get("task_id")
                        file_result["status"] = "processing_started"
                    except Exception as e:
                        file_result["status"] = "processing_failed"
                        file_result["error"] = f"Failed to start processing: {str(e)}"

            if result["overall_status"] == "all_success":
                status_code = status.HTTP_202_ACCEPTED
            elif result["overall_status"] == "partial_success":
                status_code = status.HTTP_207_MULTI_STATUS
            else:
                status_code = status.HTTP_400_BAD_REQUEST

            return Response(result, status=status_code)

        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class DatabaseRecordsAPIView(APIView):
    """
    GET /database-records/?table_name=your_table
    Allows users with 'read' access to fetch records from a MySQL table (uploaded data or flat files).
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Get records from a MySQL table by table_name (requires read access)",
        manual_parameters=[
            openapi.Parameter(
                "table_name",
                openapi.IN_QUERY,
                description="MySQL table name",
                type=openapi.TYPE_STRING,
                required=True,
            )
        ],
    )
    def get(self, request):
        user = request.user
        from .abac import validate_permissions

        if not validate_permissions(user, "read"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table_name = request.query_params.get("table_name")
        if not table_name:
            return Response(
                {"error": "Missing table_name parameter."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            # Use SQLAlchemy engine to fetch all data
            query = f"SELECT * FROM `{table_name}`"
            df = pd.read_sql(query, engine)
            # Handle NaN values to make JSON compliant
            df = df.replace({np.nan: None})
            data = df.to_dict(orient="records")
            return Response({"records": data})
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @swagger_auto_schema(
        operation_description="Post table_name to get records from a MySQL table (requires read access)",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["table_name"],
            properties={
                "table_name": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="Table name to fetch records from",
                )
            },
        ),
    )
    def post(self, request):
        user = request.user
        from .abac import validate_permissions

        if not validate_permissions(user, "read"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )
        table_name = request.data.get("table_name")
        if not table_name:
            return Response(
                {"error": "Missing table_name parameter."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            query = f"SELECT * FROM `{table_name}`"
            df = pd.read_sql(query, engine)
            # Handle NaN values to make JSON compliant
            df = df.replace({np.nan: None})
            data = df.to_dict(orient="records")
            return Response({"records": data})
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class UserManagementAPIView(APIView):
    """
    GET: List all users (manager only)
    POST: Add a new user (manager only)
    DELETE: Remove a user by id (manager only)
    """

    permission_classes = [IsAuthenticated]

    def has_manager_access(self, user):
        from .abac import validate_permissions

        # Use ABAC for manager actions
        return validate_permissions(user, "add_user")

    def get(self, request):
        if not self.has_manager_access(request.user):
            return Response(
                {"error": "Access denied. Manager permission required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        from django.contrib.auth import get_user_model

        User = get_user_model()
        queryset = User.objects.all()

        # Filter users by organizations if current user has organizations
        if request.user.organizations.exists():
            queryset = queryset.filter(
                organizations__in=request.user.organizations.all()
            ).distinct()

        users = queryset.values(
            "id", "username", "email", "role", "organizations__name"
        )
        user_list = list(users)
        return Response(user_list)

    @swagger_auto_schema(request_body=UserCreateSerializer)
    def post(self, request):
        if not self.has_manager_access(request.user):
            return Response(
                {"error": "Access denied. Manager permission required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = UserCreateSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            # Create default policy for new user
            from .models import Policy

            Policy.objects.get_or_create(
                user=user,
                defaults={
                    "can_upload": False,
                    "can_read": False,
                    "can_delete": False,
                    "can_read_all_files": False,
                    "can_add_user": False,
                    "can_delete_user": False,
                    "can_set_permissions": False,
                },
            )
            return Response(
                {
                    "message": "User created successfully",
                    "username": user.username,
                    "user_id": user.id,
                }
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @swagger_auto_schema(
        operation_description="Delete a user by id (manager only)",
        manual_parameters=[
            openapi.Parameter(
                "id",
                openapi.IN_QUERY,
                description="User ID to delete",
                type=openapi.TYPE_INTEGER,
                required=True,
            )
        ],
    )
    def delete(self, request):
        # Use ABAC for delete user
        from .abac import validate_permissions

        if not validate_permissions(request.user, "delete_user"):
            return Response(
                {"error": "Access denied. Manager permission required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        user_id = request.query_params.get("id")
        if not user_id:
            return Response(
                {"error": "User id required"}, status=status.HTTP_400_BAD_REQUEST
            )
        from django.contrib.auth import get_user_model

        User = get_user_model()
        try:
            user = User.objects.get(id=user_id)
            user.delete()
            return Response({"message": "User deleted"})
        except User.DoesNotExist:
            return Response(
                {"error": "User not found"}, status=status.HTTP_404_NOT_FOUND
            )


class URLFileUploadAPIView(APIView):
    """
    POST /upload-url/

    JSON payload:
      - url (required): URL of the file to upload
      - table_name (optional): MySQL table (default: uploaded_data)

    Behaviour:
      - Downloads file from URL and enqueues a Celery task to process it.
      - Returns a `task_id` which can be used to inspect results.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Upload file from URL",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["url"],
            properties={
                "url": openapi.Schema(
                    type=openapi.TYPE_STRING, description="URL of the file"
                ),
                "table_name": openapi.Schema(
                    type=openapi.TYPE_STRING, description="Table name (optional)"
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        url = request.data.get("url")
        table_name = request.data.get("table_name", "uploaded_data")

        if not url:
            return Response(
                {"error": "URL is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Download file from URL
            response = requests.get(url)
            response.raise_for_status()
            file_bytes = response.content

            # Save metadata for /uploaded-files/ before processing
            uploaded_file = UploadedFile.objects.create(
                filename=url.split('/')[-1],  # Use filename from URL
                table_name=table_name,
                user=user,
                rows_added=0  # Will be updated by the task
            )

            from app.tasks import process_upload_task

            # Enqueue Celery task after storing event details
            task = process_upload_task.delay(file_bytes, table_name, user.id, uploaded_file.id)

            return Response(
                {"message": "Task queued", "task_id": task.id},
                status=status.HTTP_202_ACCEPTED,
            )

        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )


class WebhookAPIView(generics.GenericAPIView):
    """
    GET /webhook/ - Returns all webhook logs
    GET /webhook/<file_id>/ - Returns single webhook log by file_id

    Requires read permission.
    """

    serializer_class = WebhookSerializer
    renderer_classes = (JSONRenderer, BrowsableAPIRenderer)
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        """
        GET /webhook/ - Returns all webhook logs
        GET /webhook/<file_id>/ - Returns single webhook log by file_id

        Requires read permission.
        """
        user = request.user
        if not validate_permissions(user, "read"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        file_id = kwargs.get('file_id')
        if file_id:
            # Single webhook retrieval
            try:
                webhook = WebhookLog.objects.get(file_id=file_id)
                # Check if user has access to this webhook (same organization)
                if user.organizations.exists() and not user.organizations.filter(
                    users__webhooklog__file_id=file_id
                ).exists():
                    return Response(
                        {"error": "Access denied. Webhook not found or access denied."},
                        status=status.HTTP_404_NOT_FOUND,
                    )
                serializer = WebhookLogSerializer(webhook)
                return Response(serializer.data)
            except WebhookLog.DoesNotExist:
                return Response(
                    {"error": "Webhook not found"},
                    status=status.HTTP_404_NOT_FOUND,
                )
        else:
            # List all webhooks
            queryset = WebhookLog.objects.all()
            if user.organizations.exists():
                queryset = queryset.filter(
                    user__organizations__in=user.organizations.all()
                ).distinct()

            serializer = WebhookLogSerializer(queryset, many=True)
            return Response(serializer.data)


class APIEndpointsAPIView(APIView):
    """
    GET /api-endpoints/

    Returns a list of all available API endpoints in the application.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Get all available API endpoints."
    )
    def get(self, request):
        from django.urls import reverse
        from django.conf import settings

        endpoints = [
            {
                "name": "login",
                "url": request.build_absolute_uri(reverse("login")),
                "method": "POST",
                "description": "User login"
            },
            {
                "name": "me",
                "url": request.build_absolute_uri(reverse("me")),
                "method": "GET",
                "description": "Get current user info and features"
            },
            {
                "name": "my-features",
                "url": request.build_absolute_uri(reverse("my-features")),
                "method": "GET",
                "description": "Get allowed features for current user"
            },
            {
                "name": "uploaded-files",
                "url": request.build_absolute_uri(reverse("uploaded-files")),
                "method": "GET",
                "description": "List uploaded files"
            },
            {
                "name": "file-upload",
                "url": request.build_absolute_uri(reverse("file-upload")),
                "method": "POST",
                "description": "Upload file for ETL processing"
            },

            {
                "name": "database-records",
                "url": request.build_absolute_uri(reverse("database-records")),
                "method": "GET/POST",
                "description": "Get records from database table"
            },
            {
                "name": "user-management",
                "url": request.build_absolute_uri(reverse("user-management")),
                "method": "GET/POST/DELETE",
                "description": "User management (manager only)"
            },
            {
                "name": "user-permissions",
                "url": request.build_absolute_uri(reverse("user-permissions")),
                "method": "GET/POST",
                "description": "User permissions management"
            },
            {
                "name": "task-status",
                "url": f"{request.build_absolute_uri('/api/')}task-status/<task_id>/",
                "method": "GET",
                "description": "Check task status by task_id"
            },
            {
                "name": "api-endpoints",
                "url": request.build_absolute_uri(reverse("api-endpoints")),
                "method": "GET",
                "description": "List all API endpoints"
            }
        ]

        return Response({
            "total_endpoints": len(endpoints),
            "endpoints": endpoints
        })


class StartProcessingWebhookAPIView(APIView):
    """
    POST /webhook/start-processing/

    Triggers TEMP DB processing for uploaded file.
    Accepts file_id and validates status is PENDING.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Start processing uploaded file into TEMP database",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File ID from upload response"
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        file_id = request.data.get("file_id")
        if not file_id:
            return Response(
                {"error": "file_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Get WebhookLog by file_id
            webhook_log = WebhookLog.objects.get(file_id=file_id, status='pending')
            if webhook_log.user != user:
                return Response(
                    {"error": "Access denied. File not owned by user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Call ProcessWebhookAPIView.trigger_processing to trigger Celery task
            task, data = ProcessWebhookAPIView.trigger_processing(file_id)

            return Response(data, status=status.HTTP_202_ACCEPTED)

        except WebhookLog.DoesNotExist:
            return Response(
                {"error": "File not found or already processed"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class StoreMetadataAPIView(APIView):
    """
    POST /store-metadata/

    Stores metadata for data stored in new_etl_db.
    Accepts file_id and creates metadata entry.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Store metadata for data in new_etl_db",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File ID from upload response"
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        file_id = request.data.get("file_id")
        if not file_id:
            return Response(
                {"error": "file_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Get WebhookLog by file_id and check status
            webhook_log = WebhookLog.objects.get(file_id=file_id, status='WAITING_FOR_CONFIRMATION')
            if webhook_log.user != user:
                return Response(
                    {"error": "Access denied. File not owned by user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Webhook status is already WAITING_FOR_CONFIRMATION
            # No need to change status

            return Response(
                {
                    "message": "Metadata stored successfully",
                    "file_id": file_id,
                    "status": "METADATA_STORED"
                },
                status=status.HTTP_202_ACCEPTED,
            )

        except WebhookLog.DoesNotExist:
            return Response(
                {"error": "File not found or not ready for metadata storage"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class StoreFileDetailsAPIView(APIView):
    """
    POST /api/store-file-details/

    Stores detailed file information uploaded by user.
    Creates or updates file metadata entry, UploadedFile, and WebhookLog.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Store detailed file information uploaded by user",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id", "filename", "file_size", "file_type", "temp_path"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="Unique file identifier"
                ),
                "filename": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="Original filename"
                ),
                "table_name": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="Target table name (optional)"
                ),
                "file_size": openapi.Schema(
                    type=openapi.TYPE_INTEGER,
                    description="File size in bytes"
                ),
                "file_type": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File extension/type"
                ),
                "temp_path": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="Temporary file path"
                ),
                "source": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="Source of the data",
                    default="file_upload"
                ),
                "count": openapi.Schema(
                    type=openapi.TYPE_INTEGER,
                    description="Number of items for API data",
                    default=0
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Validate required fields
        required_fields = ['file_id', 'filename', 'file_size', 'file_type', 'temp_path']
        for field in required_fields:
            if field not in request.data:
                return Response(
                    {"error": f"{field} is required"},
                    status=status.HTTP_400_BAD_REQUEST
                )

        file_id = request.data.get("file_id")
        filename = request.data.get("filename")
        table_name = request.data.get("table_name")
        file_size = request.data.get("file_size")
        file_type = request.data.get("file_type")
        temp_path = request.data.get("temp_path")

        try:
            # Create or update FileDetails record
            file_details, created = FileDetails.objects.get_or_create(
                file_id=file_id,
                defaults={
                    'filename': filename,
                    'table_name': table_name,
                    'file_size': file_size,
                    'file_type': file_type,
                    'temp_path': temp_path,
                    'user': user,
                    'status': 'stored'
                }
            )

            if not created:
                # Update existing record
                file_details.filename = filename
                file_details.table_name = table_name
                file_details.file_size = file_size
                file_details.file_type = file_type
                file_details.temp_path = temp_path
                file_details.status = 'stored'
                file_details.save()

            # Create UploadedFile metadata
            uploaded_file = UploadedFile.objects.create(
                filename=filename,
                table_name=table_name,
                user=user,
                rows_added=0  # Will be updated by the task
            )

            # Create WebhookLog for tracking
            webhook_log = WebhookLog.objects.create(
                file_name=filename,
                file_id=file_id,
                user=user,
                source="file_upload",
                file_size=file_size,
                file_type=file_type,
                table_name=table_name,
                status='pending',
                file_path=temp_path,
            )

            return Response(
                {
                    "message": f"File details, metadata, and webhook log {'stored' if created else 'updated'} successfully",
                    "file_id": file_id,
                    "file_details_id": file_details.id,
                    "uploaded_file_id": uploaded_file.id,
                    "webhook_log_id": webhook_log.id,
                    "status": "METADATA_STORED"
                },
                status=status.HTTP_201_CREATED,
            )

        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class TriggerProcessingWebhookAPIView(APIView):
    """
    POST /api/webhook/trigger-processing/

    Takes file details from store-file-details endpoint
    and passes to Celery for background processing.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Trigger background processing for stored file details",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File ID from store-file-details response"
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        file_id = request.data.get("file_id")
        if not file_id:
            return Response(
                {"error": "file_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Get FileDetails by file_id
            file_details = FileDetails.objects.get(file_id=file_id, user=user)
            if file_details.user != user:
                return Response(
                    {"error": "Access denied. File not owned by user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Call ProcessWebhookAPIView.trigger_processing to trigger Celery task
            task, data = ProcessWebhookAPIView.trigger_processing(file_id)

            return Response(data, status=status.HTTP_202_ACCEPTED)

        except FileDetails.DoesNotExist:
            return Response(
                {"error": "File details not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class FetchTempDataAPIView(APIView):
    """
    POST /api/fetch-temp-data/

    Fetches recently uploaded data from TEMP DB and sends it to PromoteToMainWebhookAPIView.
    Accepts file_id and validates status is temp_completed.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Fetch data from TEMP DB and send to promotion",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File ID from upload response"
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        file_id = request.data.get("file_id")

        try:
            result = ETLService.fetch_temp_data(user=user, file_id=file_id)
            return Response(result, status=status.HTTP_200_OK)
        except PermissionError as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_403_FORBIDDEN
            )
        except ValueError as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class PromoteToMainWebhookAPIView(APIView):
    """
    POST /webhook/promote-to-main/

    Fetches data from TEMP DB and promotes it to MAIN DB.
    Accepts only file_id, validates user has upload permission.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Fetch data from TEMP DB and promote to MAIN database",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File ID from upload response"
                ),
            },
        ),
    )
    def post(self, request):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        file_id = request.data.get("file_id")

        if not file_id:
            return Response(
                {"error": "file_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Check current status before attempting promotion
            from .models import WebhookLog
            webhook_log = WebhookLog.objects.get(file_id=file_id)
            if webhook_log.user != user:
                return Response(
                    {"error": "Access denied. File not owned by user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            current_status = webhook_log.status

            if current_status == 'pending':
                return Response(
                    {"error": "File processing has not started yet. Please wait for processing to begin."},
                    status=status.HTTP_409_CONFLICT,
                )
            elif current_status == 'processing':
                return Response(
                    {"error": "File is currently being processed. Please wait for processing to complete."},
                    status=status.HTTP_409_CONFLICT,
                )
            elif current_status == 'WAITING_FOR_CONFIRMATION':
                # Proceed with promotion
                from .services import ETLService
                # First fetch the data from temp DB
                temp_data = ETLService.fetch_temp_data(user=user, file_id=file_id)
                if temp_data.get('status') != 'DATA_FETCHED':
                    return Response({"error": "Failed to fetch data from temp DB"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

                # Then promote the data to main DB
                result = ETLService.promote_to_main(user=user, file_id=file_id, data=temp_data['data'])
                return Response(result, status=status.HTTP_200_OK)
            elif current_status in ['SUCCESS', 'promotion_failed']:
                # Check if user wants to force re-promotion
                force_repromote = request.data.get('force_repromote', False)
                if not force_repromote:
                    return Response(
                        {"error": f"File has already been processed. Current status: {current_status}. Set 'force_repromote': true and 'confirm': true to overwrite existing data."},
                        status=status.HTTP_409_CONFLICT,
                    )
                # Require explicit confirmation for force re-promotion
                confirm = request.data.get('confirm', False)
                if not confirm:
                    return Response(
                        {"error": "Force re-promotion requires explicit confirmation. Set 'confirm': true to proceed with overwriting existing data."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                # Allow re-promotion if force_repromote and confirm are true - proceed with promotion
                from .services import ETLService
                # First fetch the data from main DB for re-promotion
                main_data = ETLService.fetch_main_data(user=user, file_id=file_id)
                if main_data.get('status') != 'DATA_FETCHED':
                    return Response({"error": "Failed to fetch data from main DB"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

                # Then promote the data to main DB
                result = ETLService.promote_to_main(user=user, file_id=file_id, data=main_data['data'])
                return Response(result, status=status.HTTP_200_OK)
            else:
                return Response(
                    {"error": f"File is in an invalid state for promotion. Current status: {current_status}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except WebhookLog.DoesNotExist:
            return Response(
                {"error": "File not found"}, status=status.HTTP_404_NOT_FOUND
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class UserPermissionsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Get allowed operations for the current user."
    )
    def get(self, request):
        user = request.user
        from .abac import get_user_permissions

        permissions = get_user_permissions(user)
        allowed = [key for key, value in permissions.items() if value]

        return Response(
            {
                "username": user.username,
                "role": getattr(user, "role", None),
                "organizations": user.get_organization_names(),
                "allowed_operations": allowed,
                "permissions": permissions,
            }
        )

    @swagger_auto_schema(
        operation_description="Set allowed operations (policy) for a user (manager only)",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["user_id", "allowed_operations"],
            properties={
                "user_id": openapi.Schema(
                    type=openapi.TYPE_INTEGER, description="User ID to set policy for"
                ),
                "allowed_operations": openapi.Schema(
                    type=openapi.TYPE_ARRAY,
                    items=openapi.Items(
                        type=openapi.TYPE_STRING,
                        enum=[
                            "upload",
                            "read",
                            "delete",
                            "read_all_files",
                            "add_user",
                            "delete_user",
                            "set_permissions",
                        ],
                    ),
                    description="List of allowed operations",
                ),
            },
        ),
        responses={200: openapi.Response("Policy updated")},
    )
    def post(self, request):
        user = request.user
        from .abac import validate_permissions

        if not validate_permissions(user, "set_permissions"):
            return Response(
                {"error": "Access denied. Manager permission required."},
                status=status.HTTP_403_FORBIDDEN,
            )
        user_id = request.data.get("user_id")
        allowed_ops = request.data.get("allowed_operations")
        if not user_id or not isinstance(allowed_ops, list):
            return Response(
                {"error": "user_id and allowed_operations (list) required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from django.contrib.auth import get_user_model
        from .models import Policy

        User = get_user_model()
        try:
            target_user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response(
                {"error": "User not found"}, status=status.HTTP_404_NOT_FOUND
            )

        # Check if manager can modify this user's permissions
        if not validate_permissions(
            user, "set_permissions", {"target_user_id": user_id}
        ):
            return Response(
                {"error": "Access denied. Cannot modify this user's permissions."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Map allowed_ops to policy fields
        policy_data = {
            "can_upload": "upload" in allowed_ops,
            "can_read": "read" in allowed_ops,
            "can_delete": "delete" in allowed_ops,
            "can_read_all_files": "read_all_files" in allowed_ops,
            "can_add_user": "add_user" in allowed_ops,
            "can_delete_user": "delete_user" in allowed_ops,
            "can_set_permissions": "set_permissions" in allowed_ops,
        }

        policy, created = Policy.objects.get_or_create(
            user=target_user, defaults=policy_data
        )
        if not created:
            for key, value in policy_data.items():
                setattr(policy, key, value)
            policy.save()

        return Response(
            {
                "message": "Policy updated",
                "user_id": user_id,
                "allowed_operations": allowed_ops,
            }
        )


class ConfirmUploadAPIView(APIView):
    """
    POST /api/confirm-upload/<file_id>/

    Confirms upload by updating status to WAITING_FOR_CONFIRMATION.
    Does NOT automatically promote to MAIN DB - requires separate call to promotion endpoint.
    Accepts file_id in URL path, validates status is WAITING_FOR_CONFIRMATION.
    """

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_description="Confirm upload and mark as ready for manual promotion to MAIN DB",
        responses={
            200: openapi.Response("Upload confirmed - ready for manual promotion"),
            403: openapi.Response("Access denied"),
            404: openapi.Response("File not found or not ready for confirmation"),
            500: openapi.Response("Internal server error")
        },
    )
    def post(self, request, file_id):
        user = request.user
        if not validate_permissions(user, "upload"):
            return Response(
                {"error": "Access denied by ABAC policy."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            # Get WebhookLog by file_id and check status
            webhook_log = WebhookLog.objects.get(file_id=file_id, status='WAITING_FOR_CONFIRMATION')
            if webhook_log.user != user:
                return Response(
                    {"error": "Access denied. File not owned by user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Check if UploadedFile has WAITING_FOR_CONFIRMATION status
            uploaded_file = UploadedFile.objects.filter(
                user=user,
                filename=webhook_log.file_name,
                status='WAITING_FOR_CONFIRMATION'
            ).first()

            if not uploaded_file:
                return Response(
                    {"error": "File not ready for confirmation"},
                    status=status.HTTP_404_NOT_FOUND,
                )

            # Webhook status is already WAITING_FOR_CONFIRMATION, no need to change
            # Do NOT trigger automatic promotion - let user manually promote via /webhook/promote-to-main/

            return Response(
                {
                    "message": "Upload confirmed successfully. Use POST /webhook/promote-to-main/ to manually promote to MAIN DB.",
                    "file_id": file_id,
                    "status": "CONFIRMED",
                    "next_step": "Call POST /webhook/promote-to-main/ with file_id to promote to MAIN DB"
                },
                status=status.HTTP_200_OK,
            )

        except WebhookLog.DoesNotExist:
            return Response(
                {"error": "File not found or not ready for confirmation"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ProcessWebhookAPIView(APIView):
    """
    POST /api/webhook/process/

    Automated webhook that triggers TEMP DB processing for uploaded file.
    Accepts file_id and validates status is pending, updates to processing, and starts Celery task.
    No authentication required - fully automated process.
    """

    permission_classes = [AllowAny]  # No authentication required for automation

    @staticmethod
    def trigger_processing(file_id):
        """
        Static method to trigger TEMP DB processing for uploaded file.
        Delegates to processors.trigger_processing.
        """
        from .processors import trigger_processing
        return trigger_processing(file_id)

    @swagger_auto_schema(
        operation_description="Automated webhook to trigger TEMP DB processing for uploaded file",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=["file_id"],
            properties={
                "file_id": openapi.Schema(
                    type=openapi.TYPE_STRING,
                    description="File ID from upload response"
                ),
            },
        ),
    )
    def post(self, request):
        file_id = request.data.get("file_id")
        if not file_id:
            return Response(
                {"error": "file_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            task, data = self.trigger_processing(file_id)
            return Response(data, status=status.HTTP_202_ACCEPTED)

        except WebhookLog.DoesNotExist:
            return Response(
                {"error": "File not found or not in pending status"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
