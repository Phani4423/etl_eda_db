#!/usr/bin/env python3
"""
Test script to verify API authentication works correctly.
"""

import os
import sys
import requests
import zipfile
import io
from pathlib import Path

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Django setup
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
import django
django.setup()

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token

User = get_user_model()

def create_test_user_and_token():
    """Create a test user and get their token"""
    # Create or get test user
    user, created = User.objects.get_or_create(
        username='testuser_api',
        defaults={
            'email': 'test@example.com',
            'role': 'user'
        }
    )

    if created or not user.check_password('testpass123'):
        user.set_password('testpass123')
        user.save()

    # Get or create token
    token, created = Token.objects.get_or_create(user=user)

    return user, token.key

def create_test_zip():
    """Create a test ZIP file with CSV content"""
    zip_buffer = io.BytesIO()

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        csv_content = "name,age,city\nJohn,25,NYC\nJane,30,LA\n"
        zip_file.writestr('test_data.csv', csv_content)

    zip_buffer.seek(0)
    return zip_buffer

def test_api_authentication():
    """Test API authentication with proper token"""
    print("Testing API authentication...")

    # Get user and token
    user, token = create_test_user_and_token()
    print(f"Using token: {token}")

    # Create test ZIP file
    zip_file = create_test_zip()

    # API endpoint URL
    url = 'http://127.0.0.1:8000/api/upload/'

    # Headers with authentication
    headers = {
        'Authorization': f'Token {token}'
    }

    # Files for multipart/form-data
    files = {
        'file': ('test_upload.zip', zip_file, 'application/zip')
    }

    try:
        # Make the request
        response = requests.post(url, headers=headers, files=files)

        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.text}")

        if response.status_code == 202:
            print("✅ API authentication successful!")
            return True
        else:
            print("❌ API authentication failed!")
            return False

    except Exception as e:
        print(f"❌ Request failed: {str(e)}")
        return False

def test_login_endpoint():
    """Test the login endpoint to get a token"""
    print("\nTesting login endpoint...")

    # First, check if user exists in database
    try:
        user = User.objects.get(email='test@example.com')
        print(f"User found: {user.username}, email: {user.email}")
        print(f"User has usable password: {user.has_usable_password()}")
        print(f"Password check: {user.check_password('testpass123')}")
    except User.DoesNotExist:
        print("❌ User does not exist in database!")
        return None

    url = 'http://127.0.0.1:8000/api/login/'
    data = {
        'email': 'test@example.com',
        'password': 'testpass123'
    }

    try:
        response = requests.post(url, json=data)

        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.json()}")

        if response.status_code == 201:
            token = response.json().get('token')
            print(f"✅ Login successful! Token: {token}")
            return token
        else:
            print("❌ Login failed!")
            return None

    except Exception as e:
        print(f"❌ Login request failed: {str(e)}")
        return None

if __name__ == '__main__':
    print("API Authentication Test")
    print("=" * 50)

    # Test login first
    token = test_login_endpoint()

    if token:
        # Test API with the token
        success = test_api_authentication()
        if success:
            print("\n🎉 All authentication tests passed!")
        else:
            print("\n❌ Authentication tests failed!")
    else:
        print("\n❌ Cannot proceed without login token!")
