#!/usr/bin/env python3
"""
Test script for ConfirmUploadAPIView critical-path testing.
"""

import os
import sys
import requests
import zipfile
import io
import time
from pathlib import Path

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Django setup
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
import django
django.setup()

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from app.models import Policy, UploadedFile, WebhookLog

User = get_user_model()

def create_test_user_with_permissions():
    """Create a test user with upload permissions"""
    # Create or get test user
    user, created = User.objects.get_or_create(
        username='testuser_confirm',
        defaults={
            'email': 'test_confirm@example.com',
            'role': 'user'
        }
    )

    if created or not user.check_password('testpass123'):
        user.set_password('testpass123')
        user.save()

    # Create or update policy with upload permission
    policy, created = Policy.objects.get_or_create(
        user=user,
        defaults={
            'can_upload': True,
            'can_read': True,
        }
    )
    if not created:
        policy.can_upload = True
        policy.can_read = True
        policy.save()

    # Get or create token
    token, created = Token.objects.get_or_create(user=user)

    return user, token.key

def create_test_zip():
    """Create a test ZIP file with CSV content"""
    import uuid
    zip_buffer = io.BytesIO()

    filename = f'test_confirm_{uuid.uuid4().hex[:8]}.csv'

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        csv_content = "name,age,city\nJohn,25,NYC\nJane,30,LA\nBob,35,Chicago\n"
        zip_file.writestr(filename, csv_content)

    zip_buffer.seek(0)
    return zip_buffer, filename

def test_login():
    """Test login and get token"""
    print("Testing login...")

    url = 'http://127.0.0.1:8000/api/login/'
    data = {
        'email': 'test_confirm@example.com',
        'password': 'testpass123'
    }

    try:
        response = requests.post(url, json=data)
        print(f"Login Status: {response.status_code}")

        if response.status_code == 201:
            token = response.json().get('token')
            print(f"✅ Login successful! Token: {token[:10]}...")
            return token
        else:
            print(f"❌ Login failed: {response.text}")
            return None
    except Exception as e:
        print(f"❌ Login request failed: {str(e)}")
        return None

def test_file_upload(token):
    """Test file upload to get file_id"""
    print("\nTesting file upload...")

    # Create test ZIP
    zip_file, filename = create_test_zip()

    url = 'http://127.0.0.1:8000/api/upload/'
    headers = {'Authorization': f'Token {token}'}
    files = {'file': ('test_confirm.zip', zip_file, 'application/zip')}

    try:
        response = requests.post(url, headers=headers, files=files)
        print(f"Upload Status: {response.status_code}")

        if response.status_code == 202:
            data = response.json()
            print("✅ Upload successful!")
            print(f"Overall status: {data.get('overall_status')}")
            print(f"Files processed: {len(data.get('files', []))}")

            # Get file_id from the first file
            files_data = data.get('files', [])
            if files_data:
                file_id = files_data[0].get('file_id')
                print(f"File ID: {file_id}")
                print(f"Expected filename: {filename}")
                return file_id, filename
            else:
                print("❌ No file_id returned")
                return None, None
        else:
            print(f"❌ Upload failed: {response.text}")
            return None, None
    except Exception as e:
        print(f"❌ Upload request failed: {str(e)}")
        return None, None

def wait_for_temp_completion(file_id, token, filename, max_wait=30):
    """Wait for file to reach WAITING_FOR_CONFIRMATION status"""
    print(f"\nWaiting for file {file_id} to be ready for confirmation...")

    url = 'http://127.0.0.1:8000/api/uploaded-files/'
    headers = {'Authorization': f'Token {token}'}

    for i in range(max_wait):
        try:
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                files = response.json()
                for file in files:
                    if file.get('filename') == filename:
                        status = file.get('status')
                        print(f"File status: {status}")
                        if status == 'WAITING_FOR_CONFIRMATION':
                            return True
                        elif status in ['PROMOTED', 'SUCCESS']:
                            print("❌ File already promoted")
                            return False
            time.sleep(1)
        except Exception as e:
            print(f"Error checking status: {str(e)}")
            time.sleep(1)

    print("❌ Timeout waiting for WAITING_FOR_CONFIRMATION status")
    return False

def test_promote_to_main(file_id, token):
    """Test the promote-to-main API - should work now with WAITING_FOR_CONFIRMATION status"""
    print(f"\nTesting promote-to-main for file_id: {file_id}")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': file_id}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 200:
            data = response.json()
            print("✅ Promote to main successful!")
            print(f"Message: {data.get('message')}")
            print(f"Status: {data.get('status')}")
            print(f"Rows saved: {data.get('rows_saved')}")

            return True
        else:
            print(f"❌ Promote failed: {response.text}")
            return None
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return None

def wait_for_promotion(task_id, max_wait=30):
    """Wait for promotion task to complete"""
    print(f"\nWaiting for promotion task {task_id} to complete...")

    url = f'http://127.0.0.1:8000/api/task-status/{task_id}/'
    headers = {}

    for i in range(max_wait):
        try:
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                data = response.json()
                status = data.get('status')
                print(f"Task status: {status}")
                if status == 'SUCCESS':
                    result = data.get('result', {})
                    print(f"✅ Promotion successful! Rows: {result.get('rows', 0)}")
                    return True
                elif status == 'FAILURE':
                    print("❌ Promotion failed")
                    return False
            time.sleep(1)
        except Exception as e:
            print(f"Error checking task status: {str(e)}")
            time.sleep(1)

    print("❌ Timeout waiting for promotion completion")
    return False

def test_end_to_end():
    """Run the complete end-to-end test"""
    print("ConfirmUploadAPIView Critical-Path Testing")
    print("=" * 50)

    # Create user with permissions
    user, _ = create_test_user_with_permissions()
    print(f"Created test user: {user.username}")

    # Test login
    token = test_login()
    if not token:
        return False

    # Test upload
    file_id, filename = test_file_upload(token)
    if not file_id:
        return False

    # Wait for temp completion
    if not wait_for_temp_completion(file_id, token, filename):
        return False

    # Test promote to main (should work now with WAITING_FOR_CONFIRMATION status)
    result = test_promote_to_main(file_id, token)
    if not result:
        return False

    print("\n🎉 All critical-path tests passed!")
    print("✅ Manual promotion to main DB works correctly")
    return True

if __name__ == '__main__':
    success = test_end_to_end()
    if not success:
        print("\n❌ Some tests failed!")
        sys.exit(1)
