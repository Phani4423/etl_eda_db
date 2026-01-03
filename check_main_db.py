#!/usr/bin/env python3
import os
import sys
import pandas as pd
from sqlalchemy import create_engine, text

# Add the project root to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Django setup
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')
import django
django.setup()

from app.models import WebhookLog

# Check if the table exists in main DB
file_id = 'c6077a40-1c01-4ec9-b7cc-1cf30fef433a'
webhook = WebhookLog.objects.filter(file_id=file_id).first()

if webhook:
    table_name = webhook.table_name
    print(f"Checking table: {table_name} in etl_main_db")

    # Connect to main DB
    ETL_MAIN_DB_URL = "mysql+pymysql://root:root@localhost:3306/etl_main_db"
    try:
        engine = create_engine(ETL_MAIN_DB_URL, echo=False, future=True)

        # Check if table exists
        with engine.connect() as conn:
            result = conn.execute(text(f"SHOW TABLES LIKE '{table_name}'"))
            table_exists = result.fetchone() is not None

        if table_exists:
            # Get row count
            query = f"SELECT COUNT(*) as count FROM `{table_name}`"
            df = pd.read_sql(query, engine)
            row_count = df.iloc[0]['count']
            print(f"Table exists with {row_count} rows")
        else:
            print("Table does not exist in main DB")

    except Exception as e:
        print(f"Error checking main DB: {e}")
else:
    print(f"No WebhookLog found for file_id: {file_id}")
