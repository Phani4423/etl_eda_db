import requests
import json

try:
    response = requests.get('http://127.0.0.1:8000/swagger.json')
    schema = response.json()
    paths = schema.get('paths', {})
    file_upload = paths.get('/api/file-upload/', {})
    post = file_upload.get('post', {})
    parameters = post.get('parameters', [])
    print('File upload endpoint found.')
    print('Parameters:')
    for param in parameters:
        print(f'  - {param.get("name")}: {param.get("type")}')
    if not parameters:
        print('No parameters found in schema.')
        # Check for requestBody
        request_body = post.get('requestBody', {})
        if request_body:
            print('Request body found.')
            content = request_body.get('content', {})
            if 'multipart/form-data' in content:
                print('Multipart form-data found.')
                schema_obj = content['multipart/form-data'].get('schema', {})
                properties = schema_obj.get('properties', {})
                for prop_name, prop_details in properties.items():
                    print(f'  - {prop_name}: {prop_details.get("type")}')
            else:
                print('No multipart/form-data in request body.')
        else:
            print('No request body found.')
except Exception as e:
    print(f'Error: {e}')
