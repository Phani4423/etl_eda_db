# FileUploadAPIView Flowchart Diagram

## Overview
FileUploadAPIView is a Django REST Framework API view that handles ZIP file uploads for ETL (Extract, Transform, Load) processing. It implements a multi-stage workflow that extracts files from ZIP archives, validates them, processes the data through temporary storage, and allows user confirmation before promoting to the main database.

## Key Concepts Involved

### 1. **ABAC (Attribute-Based Access Control)**
- Policy-based permission system
- Checks user permissions for upload operations
- Uses Policy model to define user capabilities

### 2. **ETL Process**
- **Extract**: Parse uploaded files (CSV, Excel, JSON, XML)
- **Transform**: Clean and validate data
- **Load**: Store in temporary then main databases

### 3. **Multi-Database Architecture**
- **TEMP DB (new_etl_db)**: Staging area for processed data
- **MAIN DB (etl_main_db)**: Production database for confirmed data

### 4. **Asynchronous Processing**
- Uses Celery for background task processing
- Non-blocking file processing operations

### 5. **File Management**
- Temporary file storage during processing
- Automatic cleanup after processing
- Support for ZIP archives containing multiple files

## Flowchart Diagram

```
┌─────────────────┐
│     CLIENT      │
│ POST /api/file- │
│     upload/     │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ FileUploadAPI-  │
│     View        │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│   ABAC Check    │────▶│  Return 403     │
│ validate_permis-│     │   Forbidden     │
│ sions(user,"up- │     └─────────────────┘
│     load")      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│ Validate ZIP    │────▶│ Return 400 Bad │
│ File Extension  │     │    Request      │
└─────────┬───────┘     └─────────────────┘
          │
          ▼
┌─────────────────┐
│ Call FileSer-   │
│ vice.process_   │
│ zip_upload()    │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Extract Files   │
│ from ZIP        │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│   For Each      │
│     File        │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│ Validate File   │────▶│ Skip File -     │
│ Type (CSV/Excel)│     │   Log Error     │
└─────────┬───────┘     └─────────────────┘
          │
          ▼
┌─────────────────┐
│ Generate Unique │
│ file_id & table_│
│     name        │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Save to Temp    │
│   Location      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Create FileDe-  │
│ tails Record    │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Create Uploaded-│
│ File Record     │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Create Webhook- │
│ Log Record      │
│ status='pending'│
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Trigger Celery  │
│ Task: process_  │
│ temp_db_task.   │
│ delay(file_id)  │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ process_temp_db │
│ _task Execution │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Read File from  │
│   Temp Path     │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Parse File to   │
│ DataFrame       │
│ (CSV/Excel/JSON/│
│     XML)        │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│ DataFrame Valid?│────▶│ Update Webhook- │
│                 │     │ Log status=     │
└─────────┬───────┘     │   'failed'      │
          │            │ Return Error     │
          ▼            └─────────────────┘
┌─────────────────┐
│ Add uploaded_at │
│    Column       │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Store Data in   │
│ TEMP DB         │
│ new_etl_db.     │
│ table_name      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Update Uploaded-│
│ File            │
│ status='WAITING_│
│ FOR_CONFIRMA-   │
│ TION'           │
│ rows_added=     │
│ len(df)         │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Update Webhook- │
│ Log             │
│ status='WAITING_│
│ FOR_CONFIRMA-   │
│ TION'           │
│ metadata={col-  │
│ umns, dtypes}   │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Clean Up Temp   │
│    File         │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Return Success  │
│ Response with   │
│ file_id, task_id│
│     status      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ User Confirms   │
│ Upload          │
│ POST /api/con-  │
│ firm-upload/    │
│    {file_id}    │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ ConfirmUpload-  │
│   APIView       │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│   ABAC Check    │────▶│  Return 403     │
│ validate_permis-│     │   Forbidden     │
│ sions(user,"up- │     └─────────────────┘
│     load")      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│ WebhookLog      │────▶│ Return 404 Not  │
│ status == 'WAIT-│     │    Found        │
│ ING_FOR_CONFIR-│     └─────────────────┘
│ MATION'?        │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Return Confirma-│
│ tion Response   │
│ Ready for Manual│
│   Promotion     │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ User Promotes   │
│ to Main DB      │
│ POST /webhook/  │
│ promote-to-main/│
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ PromoteToMain-  │
│ WebhookAPIView  │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐     ┌─────────────────┐
│   ABAC Check    │────▶│  Return 403     │
│ validate_permis-│     │   Forbidden     │
│ sions(user,"up- │     └─────────────────┘
│     load")      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Fetch Data from │
│   TEMP DB       │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Validate Data   │
│    Exists       │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Store Data in   │
│ MAIN DB         │
│ etl_main_db.    │
│ table_name      │
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Update Webhook- │
│ Log             │
│ status='SUCCESS'│
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Update Uploaded-│
│ File            │
│ status='PROMOTED'│
│ promoted_at=now()│
└─────────┬───────┘
          │
          ▼
┌─────────────────┐
│ Return Success  │
│ Response        │
│ Data Promoted to│
│   MAIN DB       │
└─────────────────┘
```

## Detailed Component Breakdown

### FileUploadAPIView
- **Inheritance**: `generics.GenericAPIView`
- **Permissions**: `IsAuthenticated`
- **Parser Classes**: `MultiPartParser`, `FormParser`
- **Serializer**: `ZipFileUploadSerializer`
- **Method**: `POST`
- **Input**: ZIP file containing CSV/Excel files
- **Output**: JSON response with processing results

### Key Models Involved

#### UploadedFile
- Tracks user file uploads
- Status progression: PENDING → WAITING_FOR_CONFIRMATION → PROMOTED
- Stores metadata: filename, table_name, rows_added, timestamps

#### FileDetails
- Detailed file information
- Links to temporary file storage
- Status tracking during processing

#### WebhookLog
- Comprehensive logging for all operations
- Status tracking through entire workflow
- Stores processing metadata and errors

### Service Layer (FileService)

#### process_zip_upload()
- Handles ZIP file extraction
- Validates file types within ZIP
- Creates database records
- Triggers background processing

#### store_file_details()
- Creates FileDetails, UploadedFile, WebhookLog records
- Generates unique identifiers

#### trigger_processing()
- Initiates Celery background tasks

### Celery Tasks

#### process_temp_db_task
- Parses uploaded files to DataFrames
- Performs basic data validation
- Stores data in TEMP database
- Updates all related model statuses

### Database Architecture

#### TEMP DB (new_etl_db)
- Staging area for unconfirmed data
- Tables created dynamically with format `staging_{uuid}`
- Data remains here until user confirmation

#### MAIN DB (etl_main_db)
- Production database
- Data promoted here after user approval
- Permanent storage for confirmed ETL data

### ABAC Permission System

#### Policy Model
- Defines user capabilities:
  - `can_upload`: Allow file uploads
  - `can_read`: Allow data reading
  - `can_delete`: Allow data deletion
  - Manager permissions: `can_add_user`, `can_set_permissions`, etc.

#### validate_permissions()
- Checks user permissions for operations
- Context-aware permission validation

### Error Handling & Status Codes

#### HTTP Status Codes
- `202 ACCEPTED`: Processing started successfully
- `207 MULTI_STATUS`: Partial success (some files failed)
- `400 BAD_REQUEST`: Invalid input/validation errors
- `403 FORBIDDEN`: Permission denied
- `404 NOT_FOUND`: Resource not found
- `500 INTERNAL_SERVER_ERROR`: Server errors

#### Processing Statuses
- `pending`: Initial state
- `processing`: Background processing active
- `WAITING_FOR_CONFIRMATION`: Ready for user approval
- `SUCCESS`: Successfully promoted to main DB
- `failed`: Processing failed

### Security Considerations

#### File Validation
- MIME type checking
- File extension validation
- ZIP file integrity verification

#### Access Control
- User authentication required
- ABAC permission checks at each step
- File ownership validation

#### Data Protection
- Temporary file cleanup
- Secure file storage paths
- Database transaction safety

### Workflow States

1. **Upload Phase**: File received and validated
2. **Processing Phase**: Data extracted and stored in TEMP DB
3. **Confirmation Phase**: User reviews and confirms processing
4. **Promotion Phase**: Data moved to MAIN DB
5. **Completion Phase**: All statuses updated, cleanup performed

This workflow ensures secure, controlled ETL processing with user oversight at critical decision points.
