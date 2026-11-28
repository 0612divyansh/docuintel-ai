#!/bin/bash
cd "$(dirname "$0")"
source venv/bin/activate
echo "🚀 Starting DocuIntel AI..."
streamlit run app.py
