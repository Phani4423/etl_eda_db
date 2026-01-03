#!/usr/bin/env python3
"""
Comprehensive test script for ConfirmUploadAPIView and related endpoints.
Tests all edge cases and ensures manual promotion flow works correctly.
"""

import os
import sys
import requests
import zipfile
import io
import time
import json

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
    user, created = User.objects.get_or_create(
        username='testuser_thorough',
        defaults={
            'email': 'test_thorough@example.com',
            'role': 'user'
        }
    )

    if created or not user.check_password('testpass123'):
        user.set_password('testpass123')
        user.save()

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

    token, created = Token.objects.get_or_create(user=user)
    return user, token.key

def create_test_zip():
    """Create a test ZIP file with CSV content"""
    import uuid
    zip_buffer = io.BytesIO()
    filename = f'test_thorough_{uuid.uuid4().hex[:8]}.csv'

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        csv_content = "name,age,city\nJohn,25,NYC\nJane,30,LA\nBob,35,Chicago\n"
        zip_file.writestr(filename, csv_content)

    zip_buffer.seek(0)
    return zip_buffer, filename

def test_login():
    """Test login and get token"""
    print("1. Testing login...")

    url = 'http://127.0.0.1:8000/api/login/'
    data = {'email': 'test_thorough@example.com', 'password': 'testpass123'}

    response = requests.post(url, json=data)
    if response.status_code == 201:
        token = response.json().get('token')
        print(f"✅ Login successful! Token: {token[:10]}...")
        return token
    else:
        print(f"❌ Login failed: {response.text}")
        return None

def test_file_upload(token):
    """Test file upload to get file_id"""
    print("\n2. Testing file upload...")

    zip_file, filename = create_test_zip()
    url = 'http://127.0.0.1:8000/api/upload/'
    headers = {'Authorization': f'Token {token}'}
    files = {'file': ('test_thorough.zip', zip_file, 'application/zip')}

    response = requests.post(url, headers=headers, files=files)
    if response.status_code == 202:
        data = response.json()
        print("✅ Upload successful!")
        files_data = data.get('files', [])
        if files_data:
            file_id = files_data[0].get('file_id')
            print(f"File ID: {file_id}")
            return file_id, filename
    print(f"❌ Upload failed: {response.text}")
    return None, None

def wait_for_temp_completion(file_id, token, filename, max_wait=30):
    """Wait for file to reach WAITING_FOR_CONFIRMATION status"""
    print(f"\n3. Waiting for file {file_id} to be ready for confirmation...")

    url = 'http://127.0.0.1:8000/api/uploaded-files/'
    headers = {'Authorization': f'Token {token}'}

    for i in range(max_wait):
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            files = response.json()
            for file in files:
                if file.get('filename') == filename:
                    status = file.get('status')
                    print(f"File status: {status}")
                    if status == 'WAITING_FOR_CONFIRMATION':
                        return True
        time.sleep(1)

    print("❌ Timeout waiting for WAITING_FOR_CONFIRMATION status")
    return False

def test_confirm_upload_no_auto_promotion(file_id, token):
    """Test ConfirmUploadAPIView does NOT trigger automatic promotion"""
    print(f"\n4. Testing confirm upload (should NOT auto-promote) for file_id: {file_id}")

    url = f'http://127.0.0.1:8000/api/confirm-upload/{file_id}/'
    headers = {'Authorization': f'Token {token}'}

    response = requests.post(url, headers=headers)
    print(f"Confirm Status: {response.status_code}")

    if response.status_code == 200:
        data = response.json()
        print("✅ Confirm upload successful!")
        print(f"Message: {data.get('message')}")
        print(f"Status: {data.get('status')}")
        print(f"Next step: {data.get('next_step')}")

        # Verify no automatic promotion was triggered
        if 'task_id' in data:
            print("❌ ERROR: Automatic promotion was triggered (task_id present)")
            return False
        else:
            print("✅ No automatic promotion triggered (as expected)")
            return True
    else:
        print(f"❌ Confirm failed: {response.text}")
        return False

def test_manual_promotion_flow(file_id, token):
    """Test manual promotion to main database"""
    print(f"\n5. Testing manual promotion to main DB for file_id: {file_id}")

    url = 'http://127.0.0.1:8000/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': file_id}

    response = requests.post(url, headers=headers, json=data)
    print(f"Manual Promotion Status: {response.status_code}")

    if response.status_code == 200:
        data = response.json()
        print("✅ Manual promotion successful!")
        print(f"Message: {data.get('message')}")
        print(f"Status: {data.get('status')}")
        print(f"Rows promoted: {data.get('rows_promoted', 0)}")
        return True
    else:
        print(f"❌ Manual promotion failed: {response.text}")
        return False

def test_edge_cases(token):
    """Test various edge cases"""
    print("\n6. Testing edge cases...")

    edge_cases = [
        {
            'name': 'Invalid file_id',
            'url': 'http://127.0.0.1:8000/api/confirm-upload/invalid-file-id/',
            'method': 'POST',
            'expected_status': 404
        },
        {
            'name': 'Unauthorized access (no token)',
            'url': 'http://127.0.0.1:8000/api/confirm-upload/some-file-id/',
            'method': 'POST',
            'headers': {},
            'expected_status': 401
        },
        {
            'name': 'Wrong user file_id',
            'url': 'http://127.0.0.1:8000/api/confirm-upload/wrong-user-file-id/',
            'method': 'POST',
            'expected_status': 404
        }
    ]

    all_passed = True
    for case in edge_cases:
        print(f"Testing: {case['name']}")

        headers = case.get('headers', {'Authorization': f'Token {token}'})
        method = case['method']

        if method == 'POST':
            response = requests.post(case['url'], headers=headers)
        else:
            response = requests.get(case['url'], headers=headers)

        if response.status_code == case['expected_status']:
            print(f"✅ {case['name']}: Expected {case['expected_status']}, got {response.status_code}")
        else:
            print(f"❌ {case['name']}: Expected {case['expected_status']}, got {response.status_code}")
            all_passed = False

    return all_passed

def verify_file_status_after_confirmation(file_id, token, filename):
    """Verify file status remains WAITING_FOR_CONFIRMATION after confirmation"""
    print(f"\n7. Verifying file status after confirmation...")

    url = 'http://127.0.0.1:8000/api/uploaded-files/'
    headers = {'Authorization': f'Token {token}'}

    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        files = response.json()
        for file in files:
            if file.get('filename') == filename:
                status = file.get('status')
                print(f"File status after confirmation: {status}")
                if status == 'WAITING_FOR_CONFIRMATION':
                    print("✅ File correctly remains in WAITING_FOR_CONFIRMATION status")
                    return True
                else:
                    print(f"❌ File status changed unexpectedly to: {status}")
                    return False
    print("❌ Could not verify file status")
    return False

def test_webhook_status_tracking(file_id, token):
    """Test webhook status tracking"""
    print(f"\n8. Testing webhook status tracking...")

    url = f'http://127.0.0.1:8000/webhook/{file_id}/'
    headers = {'Authorization': f'Token {token}'}

    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        data = response.json()
        status = data.get('status')
        print(f"Webhook status: {status}")
        if status == 'WAITING_FOR_CONFIRMATION':
            print("✅ Webhook status correctly updated")
            return True
        else:
            print(f"❌ Webhook status incorrect: {status}")
            return False
    else:
        print(f"❌ Could not retrieve webhook: {response.text}")
        return False

def run_comprehensive_tests():
    """Run all comprehensive tests"""
    print("Comprehensive ConfirmUploadAPIView Testing")
    print("=" * 60)

    # Setup
    user, _ = create_test_user_with_permissions()
    print(f"Created test user: {user.username}")

    # Test 1: Login
    token = test_login()
    if not token:
        return False

    # Test 2: File upload
    file_id, filename = test_file_upload(token)
    if not file_id:
        return False

    # Test 3: Wait for temp completion
    if not wait_for_temp_completion(file_id, token, filename):
        return False

    # Test 4: Confirm upload (no auto-promotion)
    if not test_confirm_upload_no_auto_promotion(file_id, token):
        return False

    # Test 5: Verify file status
    if not verify_file_status_after_confirmation(file_id, token, filename):
        return False

    # Test 6: Test webhook status
    if not test_webhook_status_tracking(file_id, token):
        return False

    # Test 7: Manual promotion flow
    if not test_manual_promotion_flow(file_id, token):
        return False

    # Test 8: Edge cases
    if not test_edge_cases(token):
        return False

    print("\n🎉 All comprehensive tests passed!")
    print("✅ ConfirmUploadAPIView correctly prevents automatic promotion")
    print("✅ Manual promotion flow works as expected")
    print("✅ All edge cases handled properly")
    return True

if __name__ == '__main__':
    success = run_comprehensive_tests()
    if not success:
        print("\n❌ Some tests failed!")
        sys.exit(1)
    else:
        print("\n✅ All tests completed successfully!")
