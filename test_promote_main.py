#!/usr/bin/env python3
"""
Thorough testing script for PromoteToMainWebhookAPIView.
Tests all scenarios including edge cases, error paths, and multiple file_ids.
"""

import os
import sys
import requests
import zipfile
import io
import time
import uuid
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
        username='testuser_promote',
        defaults={
            'email': 'test_promote@example.com',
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

def create_test_zip(filename=None):
    """Create a test ZIP file with CSV content"""
    zip_buffer = io.BytesIO()

    if not filename:
        filename = f'test_promote_{uuid.uuid4().hex[:8]}.csv'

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
        'email': 'test_promote@example.com',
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

def upload_file(token, filename=None):
    """Upload a file and return file_id and task_id"""
    print(f"\nUploading file: {filename or 'default'}...")

    # Create test ZIP
    zip_file, actual_filename = create_test_zip(filename)

    url = 'http://127.0.0.1:8000/api/upload/'
    headers = {'Authorization': f'Token {token}'}
    files = {'file': ('test_promote.zip', zip_file, 'application/zip')}

    try:
        response = requests.post(url, headers=headers, files=files)
        print(f"Upload Status: {response.status_code}")

        if response.status_code == 202:
            data = response.json()
            print("✅ Upload successful!")
            print(f"Overall status: {data.get('overall_status')}")

            # Get file_id and task_id from the first file
            files_data = data.get('files', [])
            if files_data:
                file_id = files_data[0].get('file_id')
                task_id = files_data[0].get('task_id')
                print(f"File ID: {file_id}")
                print(f"Task ID: {task_id}")
                return file_id, task_id, actual_filename
            else:
                print("❌ No file_id returned")
                return None, None, None
        else:
            print(f"❌ Upload failed: {response.text}")
            return None, None, None
    except Exception as e:
        print(f"❌ Upload request failed: {str(e)}")
        return None, None, None

def wait_for_status(file_id, token, expected_status, max_wait=30):
    """Wait for WebhookLog to reach expected status"""
    print(f"Waiting for file {file_id} to reach status '{expected_status}'...")

    url = f'http://127.0.0.1:8000/api/webhook/{file_id}/'
    headers = {'Authorization': f'Token {token}'}

    for i in range(max_wait):
        try:
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                data = response.json()
                status = data.get('status')
                print(f"Current status: {status}")
                if status == expected_status:
                    return True
                elif status in ['stored_in_main_db', 'promotion_failed']:
                    print(f"❌ File reached final status: {status}")
                    return False
            time.sleep(1)
        except Exception as e:
            print(f"Error checking status: {str(e)}")
            time.sleep(1)

    print(f"❌ Timeout waiting for status '{expected_status}'")
    return False

def test_promote_too_early(file_id, token):
    """Test promoting before processing is complete"""
    print(f"\nTesting promote too early for file_id: {file_id}")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': file_id}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 409:
            data = response.json()
            error = data.get('error', '')
            if 'processing has not started' in error or 'currently being processed' in error:
                print("✅ Correctly rejected early promotion")
                return True
            else:
                print(f"❌ Unexpected error: {error}")
                return False
        else:
            print(f"❌ Expected 409, got {response.status_code}: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return False

def confirm_upload(file_id, token):
    """Confirm upload and promote to main DB"""
    print(f"Confirming upload for file_id: {file_id}")

    url = f'http://127.0.0.1:8000/api/confirm-upload/{file_id}/'
    headers = {'Authorization': f'Token {token}'}

    try:
        response = requests.post(url, headers=headers)
        print(f"Confirm Status: {response.status_code}")

        if response.status_code == 202:
            data = response.json()
            print("✅ Confirmation successful!")
            print(f"Task ID: {data.get('task_id')}")
            return data.get('task_id')
        else:
            print(f"❌ Confirmation failed: {response.text}")
            return None
    except Exception as e:
        print(f"❌ Confirm request failed: {str(e)}")
        return None

def promote_to_main(file_id, token):
    """Manually promote file to main DB"""
    print(f"Manually promoting file {file_id} to main DB")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': file_id}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 200:
            data = response.json()
            print("✅ Manual promotion successful!")
            print(f"Message: {data.get('message')}")
            print(f"Rows saved: {data.get('rows_saved')}")
            return True
        else:
            print(f"❌ Manual promotion failed: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return False

def test_force_repromote_success(file_id, token):
    """Test force re-promotion after file is already promoted"""
    print(f"\nTesting force re-promotion for file_id: {file_id}")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': file_id, 'force_repromote': True, 'confirm': True}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Force Re-promote Status: {response.status_code}")

        if response.status_code == 200:
            data = response.json()
            print("✅ Force re-promotion successful!")
            print(f"Message: {data.get('message')}")
            print(f"Rows sent: {data.get('rows_saved')}")
            return True
        else:
            print(f"❌ Force re-promotion failed: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Force re-promote request failed: {str(e)}")
        return False

def test_promote_already_done(file_id, token):
    """Test promoting an already promoted file"""
    print(f"\nTesting promote already done for file_id: {file_id}")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': file_id}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 409:
            data = response.json()
            error = data.get('error', '')
            if 'already been processed' in error:
                print("✅ Correctly rejected already promoted file")
                return True
            else:
                print(f"❌ Unexpected error: {error}")
                return False
        else:
            print(f"❌ Expected 409, got {response.status_code}: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return False

def test_invalid_file_id(token):
    """Test with invalid file_id"""
    print("\nTesting invalid file_id...")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {'file_id': 'invalid-file-id-12345'}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 404:
            data = response.json()
            error = data.get('error', '')
            if 'File not found' in error:
                print("✅ Correctly rejected invalid file_id")
                return True
            else:
                print(f"❌ Unexpected error: {error}")
                return False
        else:
            print(f"❌ Expected 404, got {response.status_code}: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return False

def test_missing_file_id(token):
    """Test with missing file_id"""
    print("\nTesting missing file_id...")

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token}'}
    data = {}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 400:
            data = response.json()
            error = data.get('error', '')
            if 'file_id is required' in error:
                print("✅ Correctly rejected missing file_id")
                return True
            else:
                print(f"❌ Unexpected error: {error}")
                return False
        else:
            print(f"❌ Expected 400, got {response.status_code}: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return False

def test_no_upload_permission():
    """Test with user without upload permission"""
    print("\nTesting no upload permission...")

    # Create user without upload permission
    user, created = User.objects.get_or_create(
        username='testuser_no_perm',
        defaults={
            'email': 'test_no_perm@example.com',
            'role': 'user'
        }
    )

    if created or not user.check_password('testpass123'):
        user.set_password('testpass123')
        user.save()

    # Create policy without upload permission
    policy, created = Policy.objects.get_or_create(
        user=user,
        defaults={
            'can_upload': False,
            'can_read': True,
        }
    )
    if not created:
        policy.can_upload = False
        policy.can_read = True
        policy.save()

    # Get token
    token, created = Token.objects.get_or_create(user=user)

    url = 'http://127.0.0.1:8000/api/webhook/promote-to-main/'
    headers = {'Authorization': f'Token {token.key}'}
    data = {'file_id': 'some-file-id'}

    try:
        response = requests.post(url, headers=headers, json=data)
        print(f"Promote Status: {response.status_code}")

        if response.status_code == 403:
            data = response.json()
            error = data.get('error', '')
            if 'Access denied by ABAC policy' in error:
                print("✅ Correctly rejected user without upload permission")
                return True
            else:
                print(f"❌ Unexpected error: {error}")
                return False
        else:
            print(f"❌ Expected 403, got {response.status_code}: {response.text}")
            return False
    except Exception as e:
        print(f"❌ Promote request failed: {str(e)}")
        return False

def test_multiple_files(token):
    """Test multiple files manual promotion and force re-promotion"""
    print("\nTesting multiple files manual promotion...")

    results = []

    # Upload and test 3 files
    for i in range(3):
        print(f"\n--- File {i+1} ---")

        # Upload file
        file_id, task_id, filename = upload_file(token, f'multi_test_{i}.csv')
        if not file_id:
            results.append(False)
            continue

        # Wait for processing to complete (WAITING_FOR_CONFIRMATION)
        if not wait_for_status(file_id, token, 'WAITING_FOR_CONFIRMATION'):
            results.append(False)
            continue

        # Manually promote to main DB
        if not promote_to_main(file_id, token):
            results.append(False)
            continue

        # Wait for promotion to complete
        if not wait_for_status(file_id, token, 'SUCCESS'):
            results.append(False)
            continue

        # Try force re-promote (should succeed)
        if not test_force_repromote_success(file_id, token):
            results.append(False)
            continue

        results.append(True)

    success_count = sum(results)
    print(f"\nMultiple files test: {success_count}/{len(results)} successful")
    return success_count == len(results)

def run_thorough_tests():
    """Run all thorough tests"""
    print("PromoteToMainWebhookAPIView Thorough Testing")
    print("=" * 60)

    # Create user with permissions
    user, _ = create_test_user_with_permissions()
    print(f"Created test user: {user.username}")

    # Test login
    token = test_login()
    if not token:
        print("❌ Cannot proceed without login")
        return False

    test_results = []

    # Test 1: Invalid file_id
    print("\n" + "="*50)
    print("TEST 1: Invalid file_id")
    test_results.append(test_invalid_file_id(token))

    # Test 2: Missing file_id
    print("\n" + "="*50)
    print("TEST 2: Missing file_id")
    test_results.append(test_missing_file_id(token))

    # Test 3: No upload permission
    print("\n" + "="*50)
    print("TEST 3: No upload permission")
    test_results.append(test_no_upload_permission())

    # Test 4: Promote too early
    print("\n" + "="*50)
    print("TEST 4: Promote too early")
    file_id, task_id, filename = upload_file(token)
    if file_id:
        test_results.append(test_promote_too_early(file_id, token))
    else:
        print("❌ Could not upload file for early promotion test")
        test_results.append(False)

    # Test 5: Manual promotion to main DB
    print("\n" + "="*50)
    print("TEST 5: Manual promotion to main DB")
    if file_id and wait_for_status(file_id, token, 'WAITING_FOR_CONFIRMATION'):
        # Manually promote to main DB
        if promote_to_main(file_id, token) and wait_for_status(file_id, token, 'SUCCESS'):
            test_results.append(True)
        else:
            print("❌ Manual promotion to main DB failed")
            test_results.append(False)
    else:
        print("❌ File not ready for manual promotion")
        test_results.append(False)

    # Test 6: Force re-promote already done
    print("\n" + "="*50)
    print("TEST 6: Force re-promote already done")
    if file_id:
        test_results.append(test_force_repromote_success(file_id, token))
    else:
        test_results.append(False)

    # Test 7: Multiple files
    print("\n" + "="*50)
    print("TEST 7: Multiple files")
    test_results.append(test_multiple_files(token))

    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)

    test_names = [
        "Invalid file_id",
        "Missing file_id",
        "No upload permission",
        "Promote too early",
        "Manual promotion to main DB",
        "Force re-promote already done",
        "Multiple files"
    ]

    passed = 0
    for i, (name, result) in enumerate(zip(test_names, test_results), 1):
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"Test {i}: {name} - {status}")
        if result:
            passed += 1

    print(f"\nOverall: {passed}/{len(test_results)} tests passed")

    if passed == len(test_results):
        print("🎉 All thorough tests passed!")
        return True
    else:
        print("❌ Some tests failed!")
        return False

if __name__ == '__main__':
    success = run_thorough_tests()
    if not success:
        print("\n❌ Thorough testing failed!")
        sys.exit(1)
