# TODO: Modify Django + DRF File Upload API to ZIP-only

## Tasks
- [x] Fix test_zip_upload_mixed_files test - empty files should be skipped with appropriate error message
- [x] Simplify FileUploadAPIView in app/views.py to only handle ZIP uploads
- [x] Remove multi-file upload logic from views.py
- [x] Update Swagger documentation in views.py for ZIP-only uploads
- [x] Clean up unused imports in views.py
- [x] Fix authentication issue - add IsAuthenticated permission to FileUploadAPIView
- [x] Test the modified API with existing ZIP upload tests
