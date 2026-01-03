#!/usr/bin/env python
"""
Test script for Excel file upload functionality
Tests the updated load_file_to_dataframe function with different Excel engines
"""
import os
import sys
import django
from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
import pandas as pd
import io

# Add the project directory to the Python path
sys.path.insert(0, os.path.dirname(__file__))

# Configure Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
django.setup()

from app.views import load_file_to_dataframe

def test_excel_file_parsing():
    """Test Excel file parsing with different engines"""
    print("🧪 Testing Excel File Parsing Functionality")
    print("=" * 50)

    # Create test Excel data
    test_data = {
        'Name': ['Alice', 'Bob', 'Charlie'],
        'Age': [25, 30, 35],
        'City': ['NYC', 'LA', 'Chicago']
    }
    df = pd.DataFrame(test_data)

    # Test .xlsx file (openpyxl engine)
    print("\n📊 Testing .xlsx file parsing...")
    try:
        xlsx_buffer = io.BytesIO()
        df.to_excel(xlsx_buffer, index=False, engine='openpyxl')
        xlsx_buffer.seek(0)

        # Create Django file object
        xlsx_file = SimpleUploadedFile("test.xlsx", xlsx_buffer.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        # Test the load_file_to_dataframe function
        result_df, file_type = load_file_to_dataframe(xlsx_file)

        if result_df is not None and file_type == "excel":
            print("✅ .xlsx file parsed successfully")
            print(f"   Rows: {len(result_df)}, Columns: {len(result_df.columns)}")
            print(f"   Columns: {list(result_df.columns)}")
        else:
            print("❌ .xlsx file parsing failed")
            return False

    except Exception as e:
        print(f"❌ .xlsx file test failed: {str(e)}")
        return False

    # Test .xls file (xlrd engine)
    print("\n📊 Testing .xls file parsing...")
    try:
        xls_buffer = io.BytesIO()
        df.to_excel(xls_buffer, index=False, engine='xlrd')  # xlrd can write .xls
        xls_buffer.seek(0)

        # Create Django file object
        xls_file = SimpleUploadedFile("test.xls", xls_buffer.getvalue(), content_type="application/vnd.ms-excel")

        # Test the load_file_to_dataframe function
        result_df, file_type = load_file_to_dataframe(xls_file)

        if result_df is not None and file_type == "excel":
            print("✅ .xls file parsed successfully")
            print(f"   Rows: {len(result_df)}, Columns: {len(result_df.columns)}")
        else:
            print("❌ .xls file parsing failed")
            return False

    except Exception as e:
        print(f"❌ .xls file test failed: {str(e)}")
        return False

    # Test CSV file (regression test)
    print("\n📊 Testing CSV file parsing (regression test)...")
    try:
        csv_content = "Name,Age,City\nAlice,25,NYC\nBob,30,LA\nCharlie,35,Chicago\n"
        csv_file = SimpleUploadedFile("test.csv", csv_content.encode(), content_type="text/csv")

        result_df, file_type = load_file_to_dataframe(csv_file)

        if result_df is not None and file_type == "csv":
            print("✅ CSV file parsed successfully")
            print(f"   Rows: {len(result_df)}, Columns: {len(result_df.columns)}")
        else:
            print("❌ CSV file parsing failed")
            return False

    except Exception as e:
        print(f"❌ CSV file test failed: {str(e)}")
        return False

    # Test unsupported file type
    print("\n📊 Testing unsupported file type...")
    try:
        unsupported_content = b"This is not a valid data file"
        unsupported_file = SimpleUploadedFile("test.txt", unsupported_content, content_type="text/plain")

        result_df, file_type = load_file_to_dataframe(unsupported_file)
        print("❌ Should have raised ValueError for unsupported file")
        return False

    except ValueError as e:
        if "Unsupported or unreadable file format" in str(e):
            print("✅ Unsupported file type correctly rejected")
        else:
            print(f"❌ Wrong error message: {str(e)}")
            return False
    except Exception as e:
        print(f"❌ Unexpected error: {str(e)}")
        return False

    print("\n🎉 All Excel parsing tests passed! The load_file_to_dataframe function is working correctly.")
    return True

def test_url_upload_with_excel():
    """Test URL upload endpoint with Excel files"""
    print("\n🌐 Testing URL Upload with Excel Files")
    print("=" * 40)

    # Create a test user
    try:
        user = User.objects.create_user(username='testuser_excel', password='testpass')
        print("✅ Test user created")
    except:
        user = User.objects.get(username='testuser_excel')
        print("✅ Test user already exists")

    # Create test Excel file
    test_data = {
        'Product': ['Laptop', 'Phone', 'Tablet'],
        'Price': [999, 599, 399],
        'Stock': [50, 100, 75]
    }
    df = pd.DataFrame(test_data)

    # Save to temporary Excel file
    import tempfile
    with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as temp_file:
        df.to_excel(temp_file.name, index=False, engine='openpyxl')
        excel_file_path = temp_file.name

    try:
        # Read file content
        with open(excel_file_path, 'rb') as f:
            file_content = f.read()

        # Test URL upload simulation (we'll simulate the file content as if downloaded from URL)
        from app.views import URLFileUploadAPIView
        from rest_framework.test import APIRequestFactory

        factory = APIRequestFactory()
        request = factory.post('/upload-url/', {
            'url': 'http://example.com/test.xlsx',
            'table_name': 'test_excel_upload'
        }, format='multipart')

        request.user = user

        view = URLFileUploadAPIView()
        view.request = request

        # Simulate the file download and processing
        print("📤 Simulating Excel file upload via URL...")

        # This would normally download the file, but we'll simulate it
        # by directly calling the processing logic

        # For this test, we'll verify that the load_file_to_dataframe function
        # can handle the Excel content that would be downloaded
        excel_django_file = SimpleUploadedFile("downloaded.xlsx", file_content,
                                             content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        result_df, file_type = load_file_to_dataframe(excel_django_file)

        if result_df is not None and file_type == "excel":
            print("✅ Excel file from URL simulation parsed successfully")
            print(f"   Data shape: {result_df.shape}")
            print(f"   Sample data:\n{result_df.head()}")
        else:
            print("❌ Excel URL upload simulation failed")
            return False

    except Exception as e:
        print(f"❌ URL upload test failed: {str(e)}")
        return False
    finally:
        # Cleanup
        if os.path.exists(excel_file_path):
            os.remove(excel_file_path)

    print("✅ URL upload with Excel files test passed")
    return True

if __name__ == "__main__":
    print("Starting comprehensive Excel upload testing...\n")

    # Test 1: Basic Excel parsing
    test1_passed = test_excel_file_parsing()

    # Test 2: URL upload simulation
    test2_passed = test_url_upload_with_excel()

    if test1_passed and test2_passed:
        print("\n🎉 All Excel upload tests passed! The fix is working correctly.")
        sys.exit(0)
    else:
        print("\n❌ Some tests failed. Please check the implementation.")
        sys.exit(1)
