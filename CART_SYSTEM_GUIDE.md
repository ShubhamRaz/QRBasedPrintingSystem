# 🛒 Shopping Cart System - Implementation Guide

## Overview
The QR-based printing system has been upgraded with a **shopping cart experience** that allows users to:
- Add multiple documents at once or one by one
- Review all documents in a visual card layout
- Modify print settings for each document individually
- Preview documents before finalizing
- Generate **individual QR codes** for each document (not one QR for all)

---

## 🎯 Key Features

### 1. **Add to Cart (Individual or Batch)**
- Upload files from the home page
- Files are saved temporarily with prefix `temp_` 
- Added to session cart with default settings
- Can add one file at a time or multiple files in one upload

### 2. **Shopping Cart View** (`/cart`)
- **Card-based layout** - Each document displayed as a visual card
- Shows for each document:
  - 📄 File name and icon (PDF, images, docs)
  - 📊 Page count
  - 💾 File size
  - 💰 Individual price based on settings
- **Per-document controls**:
  - Color mode (Color/B&W)
  - Number of copies
  - Double-sided printing checkbox
  - Page range (all or custom)
- **Action buttons per card**:
  - 👁️ Preview - View the document
  - 🔄 Update Settings - Save modified settings
  - 🗑️ Remove - Delete from cart
- **Cart summary header**:
  - Total documents
  - Total pages
  - Total amount
- **Footer actions**:
  - Continue Shopping - Return to upload
  - Clear Cart - Remove all items
  - Checkout - Generate QR codes

### 3. **Preview Cart Items** (`/preview_cart_item/<temp_token>`)
- PDF files: Embedded iframe viewer
- Image files: Direct display
- Other files: Info page with details
- Back button to return to cart

### 4. **Update Settings** (`/update_cart_item/<temp_token>`)
- Modify print settings for individual documents
- Recalculates price based on new settings
- Updates in session cart
- Returns to cart view

### 5. **Remove Items** (`/remove_from_cart/<temp_token>`)
- Delete individual documents from cart
- Removes temporary file from disk
- Updates session cart

### 6. **Clear Cart** (`/clear_cart`)
- Empty entire cart
- Deletes all temporary files
- Clears session

### 7. **Checkout** (`/checkout`)
- **Critical Change**: Generates **one QR code per document**
- Converts temporary files to permanent jobs
- Renames files from `temp_*` to final format
- Creates individual database entries for each document
- Each document gets unique token and QR code
- Flash message shows number of jobs created

### 8. **Cart Badge Navigation**
- Shows cart item count in navigation bar
- Red badge with white text
- Visible on all user pages (index, myjobs)

---

## 🔧 Technical Implementation

### Backend Changes (`app.py`)

#### Modified Routes:
1. **`/` (index)** - POST method:
   - Saves uploaded files as `temp_{timestamp}_{token}_{filename}`
   - Adds to `session['cart']` array
   - Redirects to `/cart` after successful upload
   - GET method: Passes `cart_count` to template

2. **New Routes Added** (8 routes):
   ```python
   /cart                           # Display cart
   /update_cart_item/<temp_token>  # Update settings
   /remove_from_cart/<temp_token>  # Remove item
   /clear_cart                     # Empty cart
   /preview_cart_item/<temp_token> # Preview document
   /checkout                       # Process cart
   ```

3. **`/myjobs`** - Modified:
   - Now passes `cart_count` to template

#### Session Cart Structure:
```python
session['cart'] = [
    {
        'temp_token': 'temp_1234567890_abcd1234',
        'filename': 'document.pdf',
        'filepath': '/path/to/temp_1234567890_abcd1234_document.pdf',
        'file_size': 102400,  # bytes
        'num_pages': 5,
        'color_mode': 'bw',
        'double_sided': False,
        'copies': 1,
        'page_range': 'all',
        'amount': 2.50  # calculated price
    },
    # ... more items
]
```

#### Checkout Logic:
```python
# For EACH document in cart:
1. Generate unique token (secrets.token_hex(8))
2. Rename temp file to final format: {token}_{filename}
3. Insert into jobs table with individual settings
4. Generate QR code for this specific document
5. Save QR code as {token}.png

# Result: Each document has its own:
- Unique token
- Database entry
- QR code
- Print settings
```

### Frontend Changes

#### New Templates:
1. **`templates/cart.html`** (500+ lines)
   - Card-based grid layout
   - Responsive design (grid collapses on mobile)
   - Per-document settings forms
   - Real-time price display
   - Preview/Update/Remove buttons
   - Sticky footer with totals and actions

2. **`templates/preview_cart_item.html`**
   - PDF viewer (iframe)
   - Image display
   - File info page
   - Back to cart button

#### Modified Templates:
1. **`templates/index.html`**
   - Added cart link with badge in navigation
   - Removed inline print settings form
   - Changed button to "🛒 Add to Cart"
   - Added cart notification section
   - CSS for `.cart-badge` styles

2. **`templates/myjobs.html`**
   - Added cart link with badge in navigation
   - CSS for `.cart-badge` styles

---

## 📋 Testing Checklist

### 1. Basic Cart Operations
- [ ] Login to the system
- [ ] Upload a single PDF file
- [ ] Verify file appears in cart
- [ ] Check cart badge shows "1"
- [ ] Upload multiple files at once
- [ ] Verify cart badge updates

### 2. Cart View
- [ ] Navigate to `/cart`
- [ ] Verify all uploaded documents appear as cards
- [ ] Check file names, page counts, file sizes display correctly
- [ ] Verify default settings (B&W, 1 copy, single-sided, all pages)
- [ ] Check individual prices displayed
- [ ] Verify totals in header (docs, pages, amount)

### 3. Modify Settings
- [ ] Change color mode to "Color" for one document
- [ ] Click "Update Settings"
- [ ] Verify price recalculates
- [ ] Change copies to 3
- [ ] Update and verify price changes
- [ ] Enable double-sided printing
- [ ] Update and verify price adjustment
- [ ] Enter custom page range (e.g., "1-3")
- [ ] Update and verify price changes

### 4. Preview Documents
- [ ] Click "Preview" on a PDF document
- [ ] Verify PDF displays in iframe
- [ ] Click "Back to Cart"
- [ ] Click "Preview" on an image file
- [ ] Verify image displays
- [ ] Click "Preview" on a non-PDF/image file
- [ ] Verify info page displays

### 5. Remove Items
- [ ] Click "Remove" on one document
- [ ] Verify document removed from cart
- [ ] Check cart badge updates
- [ ] Verify temp file deleted from disk
- [ ] Add more documents
- [ ] Click "Clear Cart"
- [ ] Verify all documents removed
- [ ] Check cart shows empty state

### 6. Checkout Process
- [ ] Add 3 different documents to cart
- [ ] Set different settings for each (e.g., doc1: B&W, doc2: Color, doc3: Double-sided)
- [ ] Click "Checkout"
- [ ] Verify success message shows "3 print jobs created"
- [ ] Navigate to "My Jobs" page
- [ ] **CRITICAL**: Verify each document has its OWN QR code (3 separate QR codes)
- [ ] Verify settings preserved for each job
- [ ] Check temp files renamed to final format in `uploads/`
- [ ] Verify QR codes saved in `qrcodes/` (one per document)

### 7. Navigation
- [ ] Check cart link appears in navigation on all pages
- [ ] Verify badge shows correct count
- [ ] Add items and check badge updates everywhere
- [ ] Clear cart and verify badge disappears

### 8. Mobile Responsiveness
- [ ] Resize browser to mobile width
- [ ] Verify cart cards stack vertically
- [ ] Check buttons remain clickable
- [ ] Test all functionality on mobile size

### 9. Edge Cases
- [ ] Try to checkout with empty cart (should show error)
- [ ] Add 50 documents (cart limit)
- [ ] Try to add 51st document (should show error)
- [ ] Upload invalid file type
- [ ] Modify settings without changing anything
- [ ] Remove last item from cart
- [ ] Navigate away from cart and back
- [ ] Check session persistence

### 10. End-to-End Workflow
- [ ] Login
- [ ] Add 2 PDFs to cart
- [ ] Modify settings for first PDF (Color, 2 copies)
- [ ] Modify settings for second PDF (B&W, Double-sided)
- [ ] Preview both documents
- [ ] Checkout
- [ ] Go to "My Jobs"
- [ ] Verify 2 separate entries with correct settings
- [ ] View QR code for first job
- [ ] View QR code for second job (should be different)
- [ ] Pay for both jobs
- [ ] Download both documents

---

## 🔍 What to Verify

### Database:
```sql
-- After checkout, check jobs table:
SELECT token, filename, color_mode, double_sided, copies, num_pages, amount 
FROM jobs 
WHERE owner_username = 'test_user' 
ORDER BY uploaded_at DESC;

-- Should see separate entries for each document
```

### File System:
```bash
# Check uploads/ folder:
ls -la uploads/

# Before checkout: temp_1234567890_abcd1234_doc1.pdf
# After checkout: abcd1234_doc1.pdf (token changed, temp_ prefix removed)

# Check qrcodes/ folder:
ls -la qrcodes/

# Should have: abcd1234.png, efgh5678.png (one QR per document)
```

### Session:
```python
# In Flask debug mode, check session:
print(session.get('cart'))

# Should show array of cart items with all settings
```

---

## 🚨 Common Issues & Solutions

### 1. **Cart Badge Not Showing**
**Problem**: Badge doesn't appear in navigation
**Solution**: 
- Check `cart_count` passed to template in route
- Verify CSS for `.cart-badge` is included
- Check if cart has items: `print(len(session.get('cart', [])))`

### 2. **Temp Files Not Deleted**
**Problem**: `temp_*` files remain after removal
**Solution**:
- Check `os.remove()` call in `/remove_from_cart` route
- Verify file path is correct
- Check file permissions

### 3. **Price Not Updating**
**Problem**: Price doesn't recalculate after settings change
**Solution**:
- Check `calculate_price()` function call
- Verify settings passed correctly
- Check `session.modified = True` is set

### 4. **One QR Code for All Documents**
**Problem**: All documents share same QR code after checkout
**Solution**:
- **This was the OLD behavior** - now fixed!
- Verify checkout loop generates unique token per document
- Check database: each document should have different `token`
- Check `qrcodes/` folder: should have multiple PNG files

### 5. **Cart Clears on Browser Refresh**
**Problem**: Cart empties when page reloads
**Solution**:
- Check Flask secret key is set: `app.secret_key`
- Verify session configuration
- Check browser cookies enabled

### 6. **Settings Not Saved**
**Problem**: Modified settings revert after update
**Solution**:
- Check `session.modified = True` after cart update
- Verify POST data received correctly
- Check form field names match backend

---

## 📊 Data Flow Diagram

```
Upload Page (/)
    |
    | [User uploads files]
    v
Session Cart (temp files)
    |
    | [User modifies settings]
    v
Cart View (/cart)
    |
    | [Per-document settings]
    | [Preview documents]
    | [Remove items]
    v
Checkout (/checkout)
    |
    | [Generate unique token per document]
    | [Rename temp files]
    | [Insert into database]
    | [Generate QR codes]
    v
My Jobs (/myjobs)
    |
    | [Each document has own QR]
    | [Individual payment]
    | [Separate download]
    v
Print Station (scanner_print.py)
    [Scan individual QR codes]
```

---

## 🎨 UI/UX Highlights

### Visual Design:
- **Card layout**: Clean, modern cards for each document
- **Icons**: File type icons (📄 PDF, 🖼️ images, 📝 docs)
- **Color coding**: 
  - Blue buttons for primary actions
  - Red button for remove
  - Green button for checkout
- **Badges**: Red circular badge for cart count
- **Responsive**: Mobile-friendly grid layout

### User Experience:
- **Add flexibility**: One-by-one or batch upload
- **Review before commit**: See all documents before finalizing
- **Individual control**: Modify each document separately
- **Visual feedback**: Icons, badges, flash messages
- **Easy navigation**: Cart link always visible
- **Clear pricing**: See cost per document and total

---

## 🚀 Next Steps

### Immediate:
1. Run the application: `python3 app.py`
2. Follow the testing checklist above
3. Report any issues found

### Future Enhancements:
- [ ] Drag-and-drop file upload
- [ ] Bulk settings update (apply same settings to multiple docs)
- [ ] Save cart for later (persistent across sessions)
- [ ] Cart sharing (generate link to share cart with others)
- [ ] Duplicate documents in cart
- [ ] Reorder documents in cart
- [ ] Add documents from file history
- [ ] Cart expiration (auto-clear after X days)
- [ ] Print preview with actual page rendering
- [ ] Estimate print time per document

---

## 📞 Support

If you encounter issues:
1. Check Flask logs: `tail -f /tmp/flask_app.log`
2. Check browser console for JavaScript errors
3. Verify database state: `sqlite3 qrprint.db "SELECT * FROM jobs;"`
4. Check file system: `ls -la uploads/ qrcodes/`
5. Review session data in Flask debug mode

---

## 🎉 Summary

**What Changed:**
- ❌ Old: Upload → Generate QR immediately → One QR for batch
- ✅ New: Upload → Add to cart → Review/Modify → Checkout → One QR per document

**Key Benefits:**
- Better user experience with shopping cart paradigm
- Flexibility to modify settings per document
- Preview before finalizing
- Individual QR codes for better tracking
- Clear pricing visibility
- Mobile-friendly interface

**Technical Improvements:**
- Session-based cart storage
- Temporary file management
- Per-document state tracking
- Batch processing on checkout
- Enhanced UI with card layout

Enjoy your new shopping cart system! 🛒✨
