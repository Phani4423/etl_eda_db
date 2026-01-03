import os
import io
import uuid
from datetime import datetime

# Third-Party Imports
import requests
import pandas as pd
from celery import shared_task
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from django.db import IntegrityError

from app.models import UploadedFile
from .abac import validate_permissions
from data.celery import app

MYSQL_USER = os.environ.get("MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "root")
MYSQL_HOST = os.environ.get("MYSQL_HOST", "localhost")
MYSQL_PORT = os.environ.get("MYSQL_PORT", "3306")
MYSQL_DB = "new_etl_db"


# Helper Functions
def get_engine():
    url = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
    return create_engine(url)


# Celery Tasks


@shared_task(bind=True)
def process_temp_db_task(self, file_id):
    """
    Celery Task #1 - TEMP DB Processing
    Read the uploaded file using file_id, validate schema and clean data,
    insert parsed data into TEMP database tables only.
    Update UploadedFile.status = TEMP_COMPLETED.
    After success, automatically trigger Webhook #2.
    """
    from app.models import User, UploadedFile, WebhookLog
    from django.utils import timezone

    try:
        # Get webhook log by file_id
        webhook = WebhookLog.objects.get(file_id=file_id)
        user = webhook.user

        if not validate_permissions(user, "upload"):
            webhook.status = 'permission_denied'
            webhook.save()
            return {"status": "error", "message": "Permission denied by ABAC"}

        # Check if status is PENDING
        uploaded_file = UploadedFile.objects.filter(
            user=user,
            filename=webhook.file_name,
            status='PENDING'
        ).first()

        if not uploaded_file:
            webhook.status = 'failed'
            webhook.save()
            return {"status": "error", "message": "No PENDING file found"}

        # Read file from temp location
        if not webhook.file_path or not os.path.exists(webhook.file_path):
            webhook.status = 'failed'
            webhook.save()
            return {"status": "error", "message": "File not found"}

        with open(webhook.file_path, 'rb') as f:
            file_bytes = f.read()

        # Parse file
        df = None
        last_error = None
        parsing_attempts = []

        # First try to decode as UTF-8 and parse as CSV
        try:
            file_text = file_bytes.decode('utf-8')
            df = pd.read_csv(io.StringIO(file_text))
            df["uploaded_at"] = datetime.utcnow()
            parsing_attempts.append("CSV from decoded UTF-8: SUCCESS")
        except Exception as e:
            parsing_attempts.append(f"CSV from decoded UTF-8: FAILED - {str(e)}")
            last_error = e

        # If that failed, try CSV without specifying encoding (pandas auto-detect)
        if df is None:
            try:
                df = pd.read_csv(io.BytesIO(file_bytes))
                df["uploaded_at"] = datetime.utcnow()
                parsing_attempts.append("CSV auto-detect: SUCCESS")
            except Exception as e:
                parsing_attempts.append(f"CSV auto-detect: FAILED - {str(e)}")
                last_error = e

        # If auto-detect failed, try CSV with different encodings
        if df is None:
            csv_encodings = ['utf-8', 'utf-8-sig', 'utf-16', 'utf-32', 'latin1', 'iso-8859-1', 'cp1252', 'cp1251']
            for encoding in csv_encodings:
                try:
                    df = pd.read_csv(io.BytesIO(file_bytes), encoding=encoding)
                    df["uploaded_at"] = datetime.utcnow()
                    parsing_attempts.append(f"CSV with {encoding}: SUCCESS")
                    break
                except Exception as e:
                    parsing_attempts.append(f"CSV with {encoding}: FAILED - {str(e)}")
                    last_error = e
                    continue

            # If still failed, try with different separators
            if df is None:
                separators = [';', '\t', '|']
                for sep in separators:
                    try:
                        df = pd.read_csv(io.BytesIO(file_bytes), sep=sep)
                        df["uploaded_at"] = datetime.utcnow()
                        parsing_attempts.append(f"CSV with separator '{sep}': SUCCESS")
                        break
                    except Exception as e:
                        parsing_attempts.append(f"CSV with separator '{sep}': FAILED - {str(e)}")
                        last_error = e
                        continue

        # If CSV failed, try other formats
        if df is None:
            parsers = [
                ("JSON", lambda c: pd.read_json(io.BytesIO(c))),
                ("XML", lambda c: pd.read_xml(io.BytesIO(c))),
            ]

            for format_name, parser in parsers:
                try:
                    df = parser(file_bytes)
                    df["uploaded_at"] = datetime.utcnow()
                    parsing_attempts.append(f"{format_name}: SUCCESS")
                    break
                except Exception as e:
                    parsing_attempts.append(f"{format_name}: FAILED - {str(e)}")
                    last_error = e

            # Try Excel with different engines
            if df is None:
                excel_engines = ['openpyxl', 'xlrd']
                for engine in excel_engines:
                    try:
                        df = pd.read_excel(io.BytesIO(file_bytes), engine=engine)
                        df["uploaded_at"] = datetime.utcnow()
                        parsing_attempts.append(f"Excel with {engine}: SUCCESS")
                        break
                    except Exception as e:
                        parsing_attempts.append(f"Excel with {engine}: FAILED - {str(e)}")
                        last_error = e

        if df is None:
            webhook.status = 'failed_parsing'
            webhook.validation_errors = {
                "error": f"Unsupported or unreadable file format. Last error: {last_error}",
                "parsing_attempts": parsing_attempts
            }
            webhook.save()
            return {
                "status": "error",
                "message": f"Unsupported or unreadable file format. Last error: {last_error}",
            }

        if df.empty:
            webhook.status = 'failed'
            webhook.validation_errors = {"error": "File contains no data"}
            webhook.save()
            return {"status": "error", "message": "File contains no data"}

        # Validate schema (basic validation - can be extended)
        # For now, just check if required columns exist (customize as needed)
        # Add your schema validation logic here

        # Insert into TEMP DB (new_etl_db)
        engine = get_engine()  # This should point to TEMP DB
        table_name = webhook.table_name

        df.to_sql(table_name, con=engine, if_exists="replace", index=False)

        # Update UploadedFile
        uploaded_file.rows_added = len(df)
        uploaded_file.status = 'WAITING_FOR_CONFIRMATION'
        uploaded_file.completed_at = timezone.now()
        uploaded_file.save()

        # Update webhook
        webhook.status = 'WAITING_FOR_CONFIRMATION'
        webhook.row_count = len(df)
        webhook.database = 'new_etl_db'
        webhook.metadata = {
            'columns': list(df.columns),
            'dtypes': df.dtypes.astype(str).to_dict(),
            'created_at': datetime.utcnow().isoformat()
        }
        webhook.save()

        # Clean up temp file
        if os.path.exists(webhook.file_path):
            os.remove(webhook.file_path)

        return {
            "status": "success",
            "rows": len(df),
            "table": table_name,
            "message": "Data stored in TEMP DB successfully, waiting for confirmation to promote to MAIN DB"
        }

    except Exception as e:
        try:
            webhook.status = 'failed'
            webhook.validation_errors = {"error": str(e)}
            webhook.save()
        except:
            pass
        return {"status": "error", "message": str(e)}





@shared_task(bind=True)
def process_webhook_task(self, webhook_id):
    """
    Process a webhook by fetching its data and executing the appropriate Celery task.
    Updates webhook status accordingly.
    """
    from app.models import WebhookLog, User

    try:
        # Fetch webhook data
        webhook = WebhookLog.objects.get(id=webhook_id)
        user = webhook.user

        # Update status to processing
        webhook.status = 'pending'  # Keep as pending during processing
        webhook.task_id = self.request.id  # Store current task ID
        webhook.save()

        result = None

        if webhook.source == 'file_upload':
            # Process file upload
            if not webhook.file_path:
                raise ValueError("File path not found in webhook")

            # Read file from temp location
            with open(webhook.file_path, 'rb') as f:
                file_bytes = f.read()

            # Execute file processing task asynchronously
            subtask = process_temp_db_task.apply_async(args=[webhook.file_id])
            result = {"status": "success", "message": "File upload task queued", "subtask_id": subtask.id}

        else:
            raise ValueError(f"Unknown source: {webhook.source}")

        # Update webhook status based on result
        if result and result.get('status') == 'success':
            webhook.status = 'success'
        else:
            webhook.status = 'failed'

        webhook.save()

        # Clean up temp file if it exists
        if webhook.file_path and os.path.exists(webhook.file_path):
            os.remove(webhook.file_path)

        return result

    except Exception as e:
        # Update webhook status to failed
        try:
            webhook.status = 'failed'
            webhook.save()
        except:
            pass  # Webhook might not exist or already failed

        return {"status": "error", "message": str(e)}
# Scenario 2: Real-Time API Ingestion with ABAC


# Updated: expects user instance as argument


# Task: Log file upload to MySQL table if user has 'read' permission
from celery import shared_task
from datetime import datetime
from app.models import User


@shared_task(bind=True)
def log_file_upload_task(self, user_id, file_type, file_count, organization):
    """
    Log file upload details to MySQL table.
    This task ALWAYS logs uploads (no ABAC restriction).
    """

    if user_id is None:
        return {"status": "error", "message": "User not provided"}

    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return {"status": "error", "message": "User not found"}

    try:
        engine = get_engine()

        # ✅ Use transaction (AUTO-COMMIT)
        with engine.begin() as conn:
            insert_sql = (
                "INSERT INTO file_upload_log "
                "(user_name, file_type, file_count, organization, upload_datetime) "
                "VALUES (%s, %s, %s, %s, %s)"
            )
            conn.execute(
                insert_sql,
                (user.username, file_type, file_count, organization, datetime.now()),
            )

        return {
            "status": "success",
            "message": "File upload logged",
            "user": user.username,
            "rows": file_count,
        }

    except Exception as e:
        return {"status": "error", "message": str(e)}





