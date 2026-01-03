import os
import uuid
from datetime import datetime
import pandas as pd
import numpy as np
from sqlalchemy import create_engine
from django.utils import timezone
from django.conf import settings
from rest_framework.authtoken.models import Token
from rest_framework import status
from rest_framework.response import Response

from .models import UploadedFile, FileDetails, WebhookLog
from .abac import validate_permissions

# Try to import magic module, set flag for availability
try:
    import magic
    MAGIC_AVAILABLE = True
except ImportError:
    MAGIC_AVAILABLE = False


class FileService:
    """Service class for file-related operations"""

    @staticmethod
    def store_file_details(user, file_id, filename, table_name, file_size, file_type, temp_path):
        """
        Store detailed file information uploaded by user.
        Creates or updates file metadata entry, UploadedFile, and WebhookLog.
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        # Validate required fields
        required_fields = ['file_id', 'filename', 'file_size', 'file_type', 'temp_path']
        for field in required_fields:
            if not locals().get(field):
                raise ValueError(f"{field} is required")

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

            return {
                "message": f"File details, metadata, and webhook log {'stored' if created else 'updated'} successfully",
                "file_id": file_id,
                "file_details_id": file_details.id,
                "uploaded_file_id": uploaded_file.id,
                "webhook_log_id": webhook_log.id,
                "status": "METADATA_STORED"
            }

        except Exception as e:
            raise Exception(f"Failed to store file details: {str(e)}")

    @staticmethod
    def trigger_processing(user, file_id):
        """
        Trigger background processing for stored file details.
        Takes file details from store-file-details endpoint
        and passes to Celery for background processing.
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        if not file_id:
            raise ValueError("file_id is required")

        try:
            # Get FileDetails by file_id
            file_details = FileDetails.objects.get(file_id=file_id, user=user)
            if file_details.user != user:
                raise PermissionError("Access denied. File not owned by user.")

            # Update file details status to processing
            file_details.status = 'processing'
            file_details.save()

            # For file uploads, trigger process_temp_db_task
            from app.tasks import process_temp_db_task
            task = process_temp_db_task.delay(file_id)

            return {
                "message": "Background processing started",
                "file_id": file_id,
                "task_id": task.id,
                "status": "PROCESSING_STARTED"
            }

        except FileDetails.DoesNotExist:
            raise Exception("File details not found")
        except Exception as e:
            raise Exception(f"Failed to trigger processing: {str(e)}")

    @staticmethod
    def process_multi_file_upload(user, files):
        """
        Process multiple files for upload.
        Each file is processed independently with unique file_id and table_name.
        Returns a summary of results for each file.

        Args:
            user: User instance
            files: List of Django file objects

        Returns:
            dict: Summary with file results and overall status
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        if not files:
            raise ValueError("No files provided")

        results = []
        successful_uploads = 0
        failed_uploads = 0

        for django_file in files:
            file_result = {
                "filename": django_file.name,
                "status": "accepted",
                "file_id": None,
                "task_id": None,
                "error": None
            }

            try:
                # Generate unique file_id and safe table_name
                file_id = str(uuid.uuid4())
                safe_table_name = f"staging_{uuid.uuid4().hex}"

                # Validate file MIME type
                try:
                    file_type = validate_file_mime(django_file)
                except ValueError as e:
                    file_result["status"] = "failed"
                    file_result["error"] = str(e)
                    failed_uploads += 1
                    results.append(file_result)
                    continue

                # Save file to temporary location
                import os
                import tempfile

                temp_dir = tempfile.gettempdir()
                temp_file_path = os.path.join(temp_dir, f"{file_id}_{django_file.name}")

                with open(temp_file_path, "wb") as temp_file:
                    for chunk in django_file.chunks():
                        temp_file.write(chunk)

                # Store file details via service layer
                FileService.store_file_details(
                    user=user,
                    file_id=file_id,
                    filename=django_file.name,
                    table_name=safe_table_name,
                    file_size=django_file.size,
                    file_type=file_type,
                    temp_path=temp_file_path
                )

                # Trigger background processing
                processing_result = FileService.trigger_processing(
                    user=user,
                    file_id=file_id
                )

                file_result["file_id"] = file_id
                file_result["task_id"] = processing_result.get("task_id")
                successful_uploads += 1

            except Exception as e:
                file_result["status"] = "failed"
                file_result["error"] = str(e)
                failed_uploads += 1

            results.append(file_result)

        # Determine overall status
        if successful_uploads > 0 and failed_uploads == 0:
            overall_status = "all_success"
        elif successful_uploads > 0 and failed_uploads > 0:
            overall_status = "partial_success"
        else:
            overall_status = "all_failed"

        return {
            "overall_status": overall_status,
            "total_files": len(files),
            "successful_uploads": successful_uploads,
            "failed_uploads": failed_uploads,
            "files": results
        }

    @staticmethod
    def process_zip_upload(user, zip_file):
        """
        Process ZIP file upload by extracting and processing CSV/Excel files inside.
        Each valid file is processed independently with unique file_id and table_name.
        Invalid files (non-CSV/Excel) are skipped with error messages but don't stop processing.

        Args:
            user: User instance
            zip_file: Django ZIP file object

        Returns:
            dict: Summary with file results and overall status
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        import zipfile
        import io
        import tempfile
        import os

        results = []
        successful_uploads = 0
        failed_uploads = 0

        # Save ZIP file to temporary location
        temp_dir = tempfile.gettempdir()
        zip_file_id = str(uuid.uuid4())
        zip_temp_path = os.path.join(temp_dir, f"{zip_file_id}_{zip_file.name}")

        with open(zip_temp_path, "wb") as temp_file:
            for chunk in zip_file.chunks():
                temp_file.write(chunk)

        try:
            # Extract ZIP file
            with zipfile.ZipFile(zip_temp_path, 'r') as zip_ref:
                # Get list of files in ZIP
                file_list = zip_ref.namelist()

                # Check if ZIP is empty
                if not file_list:
                    raise ValueError("No files provided")

                for file_name in file_list:
                    file_result = {
                        "filename": file_name,
                        "status": "accepted",
                        "file_id": None,
                        "task_id": None,
                        "error": None
                    }

                    try:
                        # Skip directories
                        if file_name.endswith('/'):
                            continue

                        # Extract file to memory
                        with zip_ref.open(file_name) as extracted_file:
                            file_content = extracted_file.read()

                        # Skip empty files
                        if len(file_content) == 0:
                            file_result["status"] = "skipped"
                            file_result["error"] = "Empty file inside ZIP"
                            failed_uploads += 1
                            results.append(file_result)
                            continue

                        # Create a file-like object for validation
                        file_like = io.BytesIO(file_content)
                        file_like.name = file_name

                        # Validate file extension (only CSV and Excel allowed inside ZIP)
                        file_extension = file_name.split('.')[-1].lower() if '.' in file_name else 'unknown'
                        if file_extension not in ['csv', 'xlsx', 'xls']:
                            file_result["status"] = "skipped"
                            file_result["error"] = f"Unsupported file type inside ZIP: {file_extension}. Only CSV and Excel files are processed."
                            failed_uploads += 1
                            results.append(file_result)
                            continue

                        # Generate unique file_id and safe table_name for this extracted file
                        file_id = str(uuid.uuid4())
                        safe_table_name = f"staging_{uuid.uuid4().hex}"

                        # Determine file type
                        if file_extension == 'csv':
                            file_type = 'text/csv'
                        else:  # xlsx or xls
                            file_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

                        # Save extracted file to temporary location
                        # Sanitize filename to remove directory separators
                        safe_filename = file_name.replace('/', '_').replace('\\', '_')
                        extracted_temp_path = os.path.join(temp_dir, f"{file_id}_{safe_filename}")
                        with open(extracted_temp_path, "wb") as temp_file:
                            temp_file.write(file_content)

                        # Store file details via service layer
                        FileService.store_file_details(
                            user=user,
                            file_id=file_id,
                            filename=file_name,
                            table_name=safe_table_name,
                            file_size=len(file_content),
                            file_type=file_type,
                            temp_path=extracted_temp_path
                        )

                        # Trigger background processing
                        processing_result = FileService.trigger_processing(
                            user=user,
                            file_id=file_id
                        )

                        file_result["file_id"] = file_id
                        file_result["task_id"] = processing_result.get("task_id")
                        successful_uploads += 1

                    except Exception as e:
                        file_result["status"] = "failed"
                        file_result["error"] = str(e)
                        failed_uploads += 1

                    results.append(file_result)

        except zipfile.BadZipFile:
            raise ValueError("Invalid ZIP file")
        finally:
            # Clean up ZIP temp file
            if os.path.exists(zip_temp_path):
                os.remove(zip_temp_path)

        # Determine overall status
        if successful_uploads > 0 and failed_uploads == 0:
            overall_status = "all_success"
        elif successful_uploads > 0 and failed_uploads > 0:
            overall_status = "partial_success"
        else:
            overall_status = "all_failed"

        return {
            "overall_status": overall_status,
            "total_files": len(results),
            "successful_uploads": successful_uploads,
            "failed_uploads": failed_uploads,
            "files": results
        }


class ETLService:
    """Service class for ETL-related operations"""

    @staticmethod
    def fetch_temp_data(user, file_id):
        """
        Fetch recently uploaded data from TEMP DB and send it to PromoteToMainWebhookAPIView.
        Accepts file_id and validates status is temp_completed.
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        if not file_id:
            raise ValueError("file_id is required")

        try:
            # Get WebhookLog by file_id and check status
            webhook_log = WebhookLog.objects.get(file_id=file_id, status='WAITING_FOR_CONFIRMATION')
            if webhook_log.user != user:
                raise PermissionError("Access denied. File not owned by user.")

            table_name = webhook_log.table_name

            # Fetch data from TEMP DB
            DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
            engine = create_engine(DB_URL, echo=False, future=True)
            query = f"SELECT * FROM `{table_name}`"
            df = pd.read_sql(query, engine)

            if df.empty:
                raise ValueError("No data found in TEMP DB")

            # Convert datetime columns to strings to make them JSON serializable
            for col in df.select_dtypes(include=['datetime', 'datetime64']).columns:
                df[col] = df[col].astype(str)

            # Convert to list of dicts
            data = df.replace({np.nan: None}).to_dict(orient='records')

            return {
                "message": "Data fetched from TEMP DB successfully",
                "file_id": file_id,
                "rows_fetched": len(data),
                "data": data,
                "status": "DATA_FETCHED"
            }

        except WebhookLog.DoesNotExist:
            raise Exception("File not found or not ready for data fetch")
        except Exception as e:
            raise Exception(f"Failed to fetch temp data: {str(e)}")

    @staticmethod
    def fetch_main_data(user, file_id):
        """
        Fetch data from MAIN DB for force re-promotion.
        Accepts file_id and validates user has access.
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        if not file_id:
            raise ValueError("file_id is required")

        try:
            # Get WebhookLog by file_id
            webhook_log = WebhookLog.objects.get(file_id=file_id)
            if webhook_log.user != user:
                raise PermissionError("Access denied. File not owned by user.")

            table_name = webhook_log.table_name

            # Fetch data from MAIN DB
            ETL_MAIN_DB_URL = "mysql+pymysql://root:root@localhost:3306/etl_main_db"
            etl_main_engine = create_engine(ETL_MAIN_DB_URL, echo=False, future=True)
            query = f"SELECT * FROM `{table_name}`"
            df = pd.read_sql(query, etl_main_engine)

            if df.empty:
                raise ValueError("No data found in MAIN DB")

            # Convert datetime columns to strings to make them JSON serializable
            for col in df.select_dtypes(include=['datetime', 'datetime64']).columns:
                df[col] = df[col].astype(str)

            # Convert to list of dicts
            data = df.replace({np.nan: None}).to_dict(orient='records')

            return {
                "message": "Data fetched from MAIN DB successfully",
                "file_id": file_id,
                "rows_fetched": len(data),
                "data": data,
                "status": "DATA_FETCHED"
            }

        except WebhookLog.DoesNotExist:
            raise Exception("File not found")
        except Exception as e:
            raise Exception(f"Failed to fetch main data: {str(e)}")

    @staticmethod
    def promote_to_main(user, file_id, data):
        """
        Receive data from FetchTempDataAPIView, validates it, and saves to MAIN DB.
        Accepts file_id and data, validates user has upload permission.
        """
        if not validate_permissions(user, "upload"):
            raise PermissionError("Access denied by ABAC policy.")

        if not file_id:
            raise ValueError("file_id is required")

        if not data or not isinstance(data, list):
            raise ValueError("data is required and must be a list")

        try:
            # Get WebhookLog by file_id
            webhook_log = WebhookLog.objects.get(file_id=file_id)
            if webhook_log.user != user:
                raise PermissionError("Access denied. File not owned by user.")

            table_name = webhook_log.table_name

            # Convert data to DataFrame
            df = pd.DataFrame(data)

            if df.empty:
                raise ValueError("No data provided")

            # Save to MAIN DB
            ETL_MAIN_DB_URL = "mysql+pymysql://root:root@localhost:3306/etl_main_db"
            etl_main_engine = create_engine(ETL_MAIN_DB_URL, echo=False, future=True)
            with etl_main_engine.begin() as conn:
                df.to_sql(table_name, con=conn, if_exists="replace", index=False)

            # Update WebhookLog
            webhook_log.status = 'SUCCESS'
            webhook_log.save()

            # Update UploadedFile
            uploaded_file = UploadedFile.objects.filter(
                user=user,
                table_name=table_name,
                status='WAITING_FOR_CONFIRMATION'
            ).first()
            if uploaded_file:
                uploaded_file.status = 'PROMOTED'
                uploaded_file.promoted_at = timezone.now()
                uploaded_file.validation_result = 'passed'
                uploaded_file.save()

            print(f"✅ DATA PROMOTED TO MAIN DB - Table: {table_name}, Rows: {len(df)}")

            return {
                "message": f"Data promoted to MAIN database table '{table_name}'",
                "file_id": file_id,
                "rows_saved": len(df),
                "status": "SUCCESS"
            }

        except WebhookLog.DoesNotExist:
            raise Exception("File not found")
        except Exception as e:
            raise Exception(f"Failed to promote to main: {str(e)}")

ALLOWED_MIME_TYPES = [
    "text/csv",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/zip",
    "application/x-zip-compressed",
]

def validate_file_mime(file):
    if MAGIC_AVAILABLE:
        mime = magic.from_buffer(file.read(2048), mime=True)
        file.seek(0)

        if mime not in ALLOWED_MIME_TYPES:
            raise ValueError(f"Unsupported file type: {mime}")

        return mime
    else:
        # Fallback validation based on file extension for testing
        filename = file.name.lower()
        if filename.endswith('.csv'):
            return 'text/csv'
        elif filename.endswith(('.xlsx', '.xls')):
            return 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        elif filename.endswith('.zip'):
            return 'application/zip'
        else:
            raise ValueError(f"Unsupported file type. Only CSV, Excel, and ZIP files are accepted. Filename: {filename}")

