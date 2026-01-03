# TODO: Fix file_type field in Django models for Excel uploads

## Steps to Complete:
- [x] Update FileDetails.file_type to models.CharField(max_length=255)
- [x] Update WebhookLog.file_type to models.CharField(max_length=255, blank=True, null=True)
- [ ] Generate Django migrations using `python manage.py makemigrations`
- [ ] Apply migrations using `python manage.py migrate`
- [ ] Verify the changes by checking the database schema or running tests

## Explanation:
Excel MIME types (e.g., "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" for .xlsx) are longer than CSV MIME types ("text/csv"), causing "Data too long" errors in the database. Updating to CharField(max_length=255) ensures sufficient space while maintaining security and compatibility.
