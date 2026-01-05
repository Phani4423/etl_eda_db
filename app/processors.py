from .models import WebhookLog
from app.tasks import process_temp_db_task


def trigger_processing(file_id):
    """
    Static method to trigger TEMP DB processing for uploaded file.
    Validates file_id, checks status is pending, updates to processing, and starts Celery task.
    Returns task object and data dict.
    """
    # Get WebhookLog by file_id and check status is pending
    webhook_log = WebhookLog.objects.get(file_id=file_id, status='pending')

    # Update status to processing
    webhook_log.status = 'processing'
    webhook_log.save()

    # Trigger Celery Task: process_temp_db_task
    task = process_temp_db_task.delay(file_id)

    return task, {
        "message": "TEMP DB processing started automatically",
        "file_id": file_id,
        "task_id": task.id,
        "status": "PROCESSING_TEMP"
    }
