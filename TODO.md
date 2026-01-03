# Refactor ETL System for Manual Promotion Only

## Tasks to Complete:
- [x] Update app/views.py: Remove checks for 'staging_completed' and 'temp_completed', only allow promotion from WAITING_FOR_CONFIRMATION
- [x] Update app/services.py: Remove references to 'temp_completed' and 'stored_in_main_db'
- [x] Update test files to expect WAITING_FOR_CONFIRMATION → PROMOTED flow
- [x] Ensure UploadedFile status is set to PROMOTED on successful promotion
- [x] Update tests to reflect upload → TEMP DB load → WAITING_FOR_CONFIRMATION → manual promote → PROMOTED
- [x] Remove or rewrite tests expecting automatic promotion
- [ ] Restart Celery and verify workflow
