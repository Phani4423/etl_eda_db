#!/usr/bin/env python3
"""
Test script for ZIP file upload functionality.
Tests the new process_zip_upload method in FileService.
"""

import os
import sys
import zipfile
import tempfile
import io
from pathlib import Path

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Django setup
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
import django
django.setup()

from django.test import TestCase
from django.core.files.base import ContentFile
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status

from app.services import FileService
from app.models import UploadedFile, FileDetails, WebhookLog

User = get_user_model()

class ZIPUploadTestCase(APITestCase):
    """Test cases for ZIP file upload functionality"""

    def setUp(self):
        """Set up test data"""
        from app.models import Policy

        # Use a unique username for each test to avoid conflicts
        import uuid
        unique_id = str(uuid.uuid4())[:8]
        username = f'testuser_{unique_id}'

        self.user = User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password='testpass123'
        )

        # Create or get policy with upload permissions
        policy, created = Policy.objects.get_or_create(
            user=self.user,
            defaults={
                'can_upload': True,
                'can_read': True,
                'can_read_all_files': False,
                'can_add_user': False,
                'can_delete_user': False,
                'can_set_permissions': False
            }
        )

        # Ensure policy has upload permission
        policy.can_upload = True
        policy.can_read = True
        policy.save()

        self.client.force_authenticate(user=self.user)

    def create_test_zip(self, files_content):
        """
        Create a test ZIP file with specified content.

        Args:
            files_content: Dict of {filename: content_string}

        Returns:
            ContentFile: Django ContentFile object
        """
        zip_buffer = io.BytesIO()

        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for filename, content in files_content.items():
                zip_file.writestr(filename, content)

        zip_buffer.seek(0)
        return ContentFile(zip_buffer.read(), name='test_upload.zip')

    def test_zip_upload_valid_files(self):
        """Test ZIP upload with valid CSV files"""
        print("Testing ZIP upload with valid CSV files...")

        # Create test CSV content
        csv1_content = "name,age,city\nJohn,25,NYC\nJane,30,LA\n"
        csv2_content = "product,price,category\nLaptop,999,Electronics\nBook,20,Education\n"

        files_content = {
            'data1.csv': csv1_content,
            'data2.csv': csv2_content
        }

        zip_file = self.create_test_zip(files_content)

        # Test the service method directly
        result = FileService.process_zip_upload(self.user, zip_file)

        # Verify results
        self.assertEqual(result['overall_status'], 'all_success')
        self.assertEqual(result['total_files'], 2)
        self.assertEqual(result['successful_uploads'], 2)
        self.assertEqual(result['failed_uploads'], 0)

        # Check that files were created in database
        for file_result in result['files']:
            self.assertEqual(file_result['status'], 'accepted')
            self.assertIsNotNone(file_result['file_id'])
            self.assertIsNotNone(file_result['task_id'])

            # Verify FileDetails was created
            file_details = FileDetails.objects.get(file_id=file_result['file_id'])
            self.assertEqual(file_details.user, self.user)
            self.assertTrue(file_details.table_name.startswith('staging_'))

        print("✓ ZIP upload with valid files passed")

    def test_zip_upload_mixed_files(self):
        """Test ZIP upload with mix of valid and invalid files"""
        print("Testing ZIP upload with mixed valid/invalid files...")

        # Create test content - mix of valid CSV, Excel, and invalid files
        csv_content = "name,age\nJohn,25\nJane,30\n"
        txt_content = "This is just text content"
        empty_content = ""

        files_content = {
            'valid.csv': csv_content,
            'invalid.txt': txt_content,
            'empty.csv': empty_content,
            'another_valid.csv': "product,price\nPhone,599\n"
        }

        zip_file = self.create_test_zip(files_content)

        # Test the service method
        result = FileService.process_zip_upload(self.user, zip_file)

        # Should have partial success - 2 valid, 2 invalid
        self.assertEqual(result['overall_status'], 'partial_success')
        self.assertEqual(result['total_files'], 4)
        self.assertEqual(result['successful_uploads'], 2)
        self.assertEqual(result['failed_uploads'], 2)

        # Check individual file results
        valid_count = 0
        skipped_count = 0

        for file_result in result['files']:
            if file_result['filename'] in ['valid.csv', 'another_valid.csv']:
                self.assertEqual(file_result['status'], 'accepted')
                self.assertIsNotNone(file_result['file_id'])
                valid_count += 1
            elif file_result['filename'] == 'invalid.txt':
                self.assertEqual(file_result['status'], 'skipped')
                self.assertIsNone(file_result['file_id'])
                self.assertIn('Unsupported file type', file_result['error'])
                skipped_count += 1
            elif file_result['filename'] == 'empty.csv':
                self.assertEqual(file_result['status'], 'skipped')
                self.assertIsNone(file_result['file_id'])
                self.assertIn('Empty file inside ZIP', file_result['error'])
                skipped_count += 1

        self.assertEqual(valid_count, 2)
        self.assertEqual(skipped_count, 2)

        print("✓ ZIP upload with mixed files passed")

    def test_zip_upload_empty_zip(self):
        """Test ZIP upload with empty ZIP file"""
        print("Testing ZIP upload with empty ZIP file...")

        zip_file = self.create_test_zip({})

        with self.assertRaises(ValueError) as context:
            FileService.process_zip_upload(self.user, zip_file)

        self.assertIn("No files provided", str(context.exception))
        print("✓ Empty ZIP upload test passed")

    def test_zip_upload_corrupted_zip(self):
        """Test ZIP upload with corrupted ZIP file"""
        print("Testing ZIP upload with corrupted ZIP file...")

        # Create a corrupted "ZIP" file (just some random content)
        corrupted_content = b"This is not a valid ZIP file content"
        zip_file = ContentFile(corrupted_content, name='corrupted.zip')

        with self.assertRaises(ValueError) as context:
            FileService.process_zip_upload(self.user, zip_file)

        self.assertIn("Invalid ZIP file", str(context.exception))

        print("✓ Corrupted ZIP upload test passed")

    def test_zip_upload_api_endpoint(self):
        """Test ZIP upload through API endpoint"""
        print("Testing ZIP upload through API endpoint...")

        # Create test CSV content
        csv_content = "name,age,city\nJohn,25,NYC\nJane,30,LA\n"
        files_content = {'test_data.csv': csv_content}
        zip_file = self.create_test_zip(files_content)

        # Make API request
        response = self.client.post(
            '/api/upload/',
            {'file': zip_file},
            format='multipart'
        )

        # Should return 202 Accepted for successful processing
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

        response_data = response.data
        self.assertEqual(response_data['overall_status'], 'all_success')
        self.assertEqual(response_data['total_files'], 1)
        self.assertEqual(response_data['successful_uploads'], 1)

        print("✓ ZIP upload API endpoint test passed")

    def test_single_file_upload_service_still_works(self):
        """Test that single file upload service still works after ZIP changes"""
        print("Testing that single file upload service still works...")

        csv_content = ContentFile(b"name,age\nJohn,25\nJane,30\n", name='single_test.csv')

        # Test the service method directly
        result = FileService.process_multi_file_upload(self.user, [csv_content])

        # Should have all success
        self.assertEqual(result['overall_status'], 'all_success')
        self.assertEqual(result['total_files'], 1)
        self.assertEqual(result['successful_uploads'], 1)

        print("✓ Single file upload service still works")

    def test_multi_file_upload_service_still_works(self):
        """Test that multi-file upload service still works after ZIP changes"""
        print("Testing that multi-file upload service still works...")

        csv1_content = ContentFile(b"name,age\nJohn,25\n", name='multi1.csv')
        csv2_content = ContentFile(b"name,city\nJane,NYC\n", name='multi2.csv')

        # Test the service method directly
        result = FileService.process_multi_file_upload(self.user, [csv1_content, csv2_content])

        # Should have all success
        self.assertEqual(result['overall_status'], 'all_success')
        self.assertEqual(result['total_files'], 2)
        self.assertEqual(result['successful_uploads'], 2)

        print("✓ Multi-file upload service still works")

    def test_zip_upload_with_directory_paths(self):
        """Test ZIP upload with files in directory structures"""
        print("Testing ZIP upload with directory paths...")

        # Create test CSV content
        csv1_content = "name,age,city\nJohn,25,NYC\nJane,30,LA\n"
        csv2_content = "product,price,category\nLaptop,999,Electronics\nBook,20,Education\n"

        files_content = {
            'New folder/customers-1000.csv': csv1_content,
            'New folder/products.csv': csv2_content,  # Changed to .csv since content is CSV
            'another_folder/data.csv': "id,value\n1,100\n2,200\n"
        }

        zip_file = self.create_test_zip(files_content)

        # Test the service method directly
        result = FileService.process_zip_upload(self.user, zip_file)

        # Verify results
        self.assertEqual(result['overall_status'], 'all_success')
        self.assertEqual(result['total_files'], 3)
        self.assertEqual(result['successful_uploads'], 3)
        self.assertEqual(result['failed_uploads'], 0)

        # Check that files were created in database with sanitized filenames
        for file_result in result['files']:
            self.assertEqual(file_result['status'], 'accepted')
            self.assertIsNotNone(file_result['file_id'])
            self.assertIsNotNone(file_result['task_id'])

            # Verify FileDetails was created
            file_details = FileDetails.objects.get(file_id=file_result['file_id'])
            self.assertEqual(file_details.user, self.user)
            self.assertTrue(file_details.table_name.startswith('staging_'))

        print("✓ ZIP upload with directory paths passed")


def run_tests():
    """Run all ZIP upload tests"""
    print("Running ZIP Upload Tests...")
    print("=" * 50)

    # Create test suite
    import unittest
    suite = unittest.TestLoader().loadTestsFromTestCase(ZIPUploadTestCase)
    runner = unittest.TextTestRunner(verbosity=2)

    # Run tests
    result = runner.run(suite)

    print("=" * 50)
    if result.wasSuccessful():
        print("🎉 All ZIP upload tests passed!")
        return True
    else:
        print(f"❌ {len(result.failures)} tests failed, {len(result.errors)} errors")
        return False


if __name__ == '__main__':
    success = run_tests()
    sys.exit(0 if success else 1)
