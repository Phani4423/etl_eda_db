# ETL System Workflow Diagram - Manual Promotion Only

```
+-------------------+     +-------------------+     +-------------------+
|                   |     |                   |     |                   |
|   File Upload     | --> |  Process to TEMP  | --> | WAITING_FOR_      |
|   (ZIP/Single)    |     |       DB          |     | CONFIRMATION      |
|                   |     |                   |     |                   |
+-------------------+     +-------------------+     +-------------------+
         |                         |                         |
         |                         |                         |
         v                         v                         v
+-------------------+     +-------------------+     +-------------------+
|                   |     |                   |     |                   |
|   Store File      |     |   Validate &      |     |   Manual          |
|   Details         |     |   Clean Data      |     |   Confirmation    |
|                   |     |                   |     |                   |
+-------------------+     +-------------------+     +-------------------+
                                                       |
                                                       |
                                                       v
                                              +-------------------+
                                              |                   |
                                              |   Manual          |
                                              |   Promotion to    |
                                              |   MAIN DB         |
                                              |                   |
                                              +-------------------+
                                                       |
                                                       |
                                                       v
                                              +-------------------+
                                              |                   |
                                              |   Data Stored in  |
                                              |   MAIN DB         |
                                              |   (Final State)   |
                                              |                   |
                                              +-------------------+
```

## Workflow Steps:

1. **File Upload**: User uploads a ZIP file or single file via API endpoint
2. **Store File Details**: System stores file metadata, UploadedFile, and WebhookLog records
3. **Trigger Processing**: Background task processes file to TEMP DB (new_etl_db)
4. **TEMP DB Processing**: File is parsed, validated, and loaded into TEMP DB table
5. **WAITING_FOR_CONFIRMATION**: Status updated to WAITING_FOR_CONFIRMATION - no automatic promotion
6. **Manual Confirmation**: User explicitly confirms upload via confirmation endpoint
7. **Manual Promotion**: User manually promotes data from TEMP DB to MAIN DB via promotion endpoint
8. **MAIN DB Storage**: Data is stored in MAIN DB (etl_main_db) and status updated to final state

## Key Changes for Manual Promotion:

- Removed automatic promotion after TEMP DB loading
- Added WAITING_FOR_CONFIRMATION status to enforce manual review
- Process stops at TEMP DB until user manually confirms and promotes
- No legacy statuses like 'TEMP_COMPLETED', 'APPROVED', 'SUCCESS', 'stored_in_main_db'

## Status Flow:

- `pending` → `processing` → `WAITING_FOR_CONFIRMATION` → `stored_in_main_db`

## API Endpoints Involved:

- `POST /api/file-upload/` - Upload file
- `POST /api/store-file-details/` - Store metadata
- `POST /api/webhook/trigger-processing/` - Start TEMP DB processing
- `POST /api/confirm-upload/<file_id>/` - Manual confirmation
- `POST /webhook/promote-to-main/` - Manual promotion to MAIN DB
