#!/usr/bin/env python3
import os
import sys
import django

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Django setup
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
django.setup()

from app.models import WebhookLog

# Check the status of the specific file_id
file_id = 'c6077a40-1c01-4ec9-b7cc-1cf30fef433a'
webhook = WebhookLog.objects.filter(file_id=file_id).first()

if webhook:
    print(f"File ID: {webhook.file_id}")
    print(f"Status: {webhook.status}")
    print(f"Created at: {webhook.created_at}")
    print(f"User: {webhook.user.username}")
    print(f"File name: {webhook.file_name}")
    print(f"Table name: {webhook.table_name}")
else:
    print(f"No WebhookLog found for file_id: {file_id}")
