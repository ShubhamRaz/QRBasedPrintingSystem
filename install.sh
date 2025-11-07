#!/bin/bash
# Installation script for QR-Based Printing System - Enhanced Edition

echo "🚀 Installing QR-Based Printing System - Enhanced Edition"
echo "=========================================================="
echo ""

# Check Python version
echo "📋 Checking Python version..."
python3 --version

# Create virtual environment (recommended)
echo ""
echo "📦 Creating virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Upgrade pip
echo ""
echo "⬆️  Upgrading pip..."
pip install --upgrade pip

# Install dependencies
echo ""
echo "📥 Installing dependencies..."
pip install -r requirements.txt

# Check installation
echo ""
echo "✅ Checking installation..."
python3 -c "import flask; print('✓ Flask installed')"
python3 -c "import qrcode; print('✓ QRCode installed')"
python3 -c "import PyPDF2; print('✓ PyPDF2 installed')"

echo ""
echo "🎉 Installation complete!"
echo ""
echo "Next steps:"
echo "1. Activate virtual environment: source venv/bin/activate"
echo "2. Create admin account: python3 create_admin.py"
echo "3. Run the app: python3 app.py"
echo "4. Visit: http://localhost:5000"
echo ""
echo "For scanner station:"
echo "5. Run scanner: python3 scanner_print.py"
echo ""
echo "📖 Documentation: docs/QUICK_START.md"
echo "✨ New features: docs/NEW_FEATURES.md"
