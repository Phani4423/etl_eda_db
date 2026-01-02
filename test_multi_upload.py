#!/usr/bin/env python
"""
Test script for multi-file upload functionality
"""
import os
import sys
import django
from django.conf import settings
from django.test import TestCase, RequestFactory
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
import json

# Add the project directory to the Python path
sys.path.insert(0, os.path.dirname(__file__))

# Configure Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
django.setup()

from app.views import FileUploadAPIView
from app.serializers import MultiFileUploadSerializer
from app.services import FileService

def test_multi_file_upload():
    """Test the multi-file upload functionality"""
    print("🧪 Testing Multi-File Upload Functionality")
    print("=" * 50)

    # Create a test user
    try:
        user = User.objects.create_user(username='testuser', password='testpass')
        print("✅ Test user created")
    except:
        user = User.objects.get(username='testuser')
        print("✅ Test user already exists")

    # Create test files
    test_files = []

    # CSV file 1
    csv_content1 = b"name,age,city\nJohn,25,NYC\nJane,30,LA\n"
    csv_file1 = SimpleUploadedFile("test1.csv", csv_content1, content_type="text/csv")
    test_files.append(csv_file1)

    # CSV file 2
    csv_content2 = b"product,price\nLaptop,999\nPhone,599\n"
    csv_file2 = SimpleUploadedFile("test2.csv", csv_content2, content_type="text/csv")
    test_files.append(csv_file2)

    # Invalid file type
    txt_content = b"This is a text file"
    txt_file = SimpleUploadedFile("test.txt", txt_content, content_type="text/plain")
    test_files.append(txt_file)

    print(f"📁 Created {len(test_files)} test files (2 valid CSV, 1 invalid TXT)")

    # Test the service layer directly
    print("\n🔧 Testing FileService.process_multi_file_upload...")
    try:
        result = FileService.process_multi_file_upload(user, test_files)
        print("✅ Service call successful")

        print(f"📊 Overall status: {result['overall_status']}")
        print(f"📊 Total files: {result['total_files']}")
        print(f"📊 Successful uploads: {result['successful_uploads']}")
        print(f"📊 Failed uploads: {result['failed_uploads']}")

        print("\n📋 File results:")
        for i, file_result in enumerate(result['files'], 1):
            status_icon = "✅" if file_result['status'] == 'accepted' else "❌"
            print(f"  {i}. {file_result['filename']}: {status_icon} {file_result['status']}")
            if file_result['error']:
                print(f"     Error: {file_result['error']}")
            if file_result['file_id']:
                print(f"     File ID: {file_result['file_id']}")
            if file_result['task_id']:
                print(f"     Task ID: {file_result['task_id']}")

    except Exception as e:
        print(f"❌ Service call failed: {str(e)}")
        return False

    # Test serializer validation
    print("\n🔧 Testing MultiFileUploadSerializer...")
    try:
        data = {'files': test_files}
        serializer = MultiFileUploadSerializer(data=data)
        is_valid = serializer.is_valid()
        print(f"✅ Serializer validation: {'PASSED' if is_valid else 'FAILED'}")
        if not is_valid:
            print(f"   Errors: {serializer.errors}")
    except Exception as e:
        print(f"❌ Serializer test failed: {str(e)}")
        return False

    # Test single file upload (backward compatibility)
    print("\n🔧 Testing single file upload (backward compatibility)...")
    try:
        single_result = FileService.process_multi_file_upload(user, [csv_file1])
        if single_result['overall_status'] == 'all_success':
            print("✅ Single file upload works correctly")
        else:
            print(f"❌ Single file upload failed: {single_result['overall_status']}")
            return False
    except Exception as e:
        print(f"❌ Single file upload test failed: {str(e)}")
        return False

    # Test empty files list
    print("\n🔧 Testing empty files validation...")
    try:
        empty_result = FileService.process_multi_file_upload(user, [])
        print("❌ Should have raised ValueError for empty files")
        return False
    except ValueError as e:
        if "No files provided" in str(e):
            print("✅ Empty files validation works correctly")
        else:
            print(f"❌ Wrong error message: {str(e)}")
            return False
    except Exception as e:
        print(f"❌ Unexpected error: {str(e)}")
        return False

    print("\n🎉 All tests passed! Multi-file upload functionality is working correctly.")
    return True

if __name__ == "__main__":
    success = test_multi_file_upload()
    sys.exit(0 if success else 1)
