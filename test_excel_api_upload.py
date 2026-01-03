#!/usr/bin/env python
"""
Test script for Excel file upload through API endpoints
Tests the complete Excel upload workflow including the load_file_to_dataframe fix
"""
import os
import sys
import django
from django.conf import settings

# Configure Django settings first
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
django.setup()

import requests
import pandas as pd
import io
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import User
from rest_framework.authtoken.models import Token
from app.services import FileService

def test_excel_file_api_upload():
    """Test Excel file upload through the complete API workflow"""
    print("🧪 Testing Excel File Upload through API")
    print("=" * 50)

    # Create test user and token
    try:
        user = User.objects.create_user(username='testuser_excel_api', password='testpass')
        token = Token.objects.create(user=user)
        print("✅ Test user and token created")
    except:
        user = User.objects.get(username='testuser_excel_api')
        token = Token.objects.get(user=user)
        print("✅ Test user and token already exist")

    # Create test Excel data
    test_data = {
        'Name': ['Alice', 'Bob', 'Charlie', 'Diana'],
        'Age': [25, 30, 35, 28],
        'City': ['NYC', 'LA', 'Chicago', 'Miami'],
        'Salary': [50000, 60000, 70000, 55000]
    }
    df = pd.DataFrame(test_data)

    # Test .xlsx file upload
    print("\n📊 Testing .xlsx file upload through API...")

    # Create Excel file in memory
    xlsx_buffer = io.BytesIO()
    df.to_excel(xlsx_buffer, index=False, engine='openpyxl')
    xlsx_buffer.seek(0)

    # Create Django file object
    xlsx_file = SimpleUploadedFile(
        "test_excel_upload.xlsx",
        xlsx_buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    try:
        # Test the service layer directly (simulating what the API does)
        result = FileService.process_multi_file_upload(user, [xlsx_file])

        if result['overall_status'] == 'all_success':
            print("✅ Excel file upload through service layer successful")
            print(f"   Files processed: {result['successful_uploads']}")
            file_result = result['files'][0]
            print(f"   File ID: {file_result['file_id']}")
            print(f"   Task ID: {file_result['task_id']}")
        else:
            print(f"❌ Excel file upload failed: {result['overall_status']}")
            if result['files']:
                print(f"   Error: {result['files'][0].get('error', 'Unknown error')}")
            return False

    except Exception as e:
        print(f"❌ Excel file upload test failed: {str(e)}")
        return False

    # Test with actual HTTP request (if server is running)
    print("\n🌐 Testing Excel upload via HTTP request...")

    # Check if server is running
    try:
        response = requests.get('http://127.0.0.1:8000/api/status/', timeout=5)
        server_running = response.status_code == 200
    except:
        server_running = False

    if server_running:
        print("✅ Server is running, testing HTTP upload...")

        # Prepare file for HTTP upload
        xlsx_buffer.seek(0)
        files = {'file': ('test_excel_api.xlsx', xlsx_buffer, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}

        headers = {
            'Authorization': f'Token {token.key}'
        }

        try:
            response = requests.post(
                'http://127.0.0.1:8000/api/upload/',
                files=files,
                headers=headers,
                timeout=30
            )

            if response.status_code == 202:
                response_data = response.json()
                if response_data.get('overall_status') == 'all_success':
                    print("✅ Excel file upload via HTTP successful")
                    print(f"   Status: {response_data['overall_status']}")
                    print(f"   Files processed: {response_data['successful_uploads']}")
                else:
                    print(f"❌ HTTP upload failed: {response_data.get('overall_status')}")
                    return False
            else:
                print(f"❌ HTTP request failed with status {response.status_code}")
                print(f"   Response: {response.text}")
                return False

        except Exception as e:
            print(f"❌ HTTP upload test failed: {str(e)}")
            return False
    else:
        print("⚠️  Server not running, skipping HTTP test")

    # Test error handling with corrupted Excel file
    print("\n📊 Testing error handling with invalid Excel file...")

    # Create a fake Excel file (just text content)
    invalid_excel = SimpleUploadedFile(
        "invalid.xlsx",
        b"This is not an Excel file",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    try:
        result = FileService.process_multi_file_upload(user, [invalid_excel])

        # Should fail because it's not valid Excel
        if result['overall_status'] == 'all_failed':
            print("✅ Invalid Excel file correctly rejected")
            if result['files'] and 'error' in result['files'][0]:
                print(f"   Error message: {result['files'][0]['error']}")
        else:
            print(f"❌ Invalid Excel file was not rejected: {result['overall_status']}")
            return False

    except Exception as e:
        print(f"❌ Invalid Excel test failed: {str(e)}")
        return False

    print("\n🎉 All Excel API upload tests passed! The Excel upload functionality is working correctly.")
    return True

if __name__ == "__main__":
    print("Starting Excel API upload testing...\n")

    success = test_excel_file_api_upload()

    if success:
        print("\n🎉 All Excel upload tests passed! The fix is working correctly.")
        sys.exit(0)
    else:
        print("\n❌ Some Excel upload tests failed. Please check the implementation.")
        sys.exit(1)
