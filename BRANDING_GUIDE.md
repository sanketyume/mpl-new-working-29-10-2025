# Branding Configuration Guide

## Overview
This application supports dual branding:
1. **Customer Branding** - Customer logo and colors
2. **Developer Branding** - "Developed by Datanimics Technologies based on IndustriFusion™ Platform"

## Quick Setup

### 1. Add Customer Logo

**Step 1:** Prepare your logo file
- Format: PNG, SVG, or JPG
- Recommended size: 180x48px (or proportional)
- Transparent background recommended
- File name: `customer-logo.png` or `customer-logo.svg`

**Step 2:** Add logo to project
```bash
# Copy your logo file to the public folder
cp /path/to/your/logo.png /app/frontend/public/customer-logo.png
```

**Step 3:** Update branding configuration
Edit `/app/frontend/src/config/brandingConfig.js`:

```javascript
customer: {
  name: 'Your Customer Name',
  logo: '/customer-logo.png',  // Update with your logo filename
  logoAlt: 'Your Customer Logo',
  primaryColor: '#your-color',
  enabled: true  // Set to true to show customer branding
}
```

### 2. Configure Application Details

```javascript
application: {
  name: 'Your Application Name',
  shortName: 'YAN',
  tagline: 'Your tagline here',
  icon: '/icon-192x192.svg'
}
```

### 3. Developer Branding (Already Set)

The developer branding is already configured:
```javascript
developer: {
  companyName: 'Datanimics Technologies',
  platform: 'IndustriFusion™ Platform',
  website: 'https://datanimics.com',
  fullText: 'Developed by Datanimics Technologies based on IndustriFusion™ Platform',
  showInFooter: true,
  showInLogin: true,
  showInHeader: false
}
```

## Where Branding Appears

### Customer Logo
- ✅ **Navigation Header** (top right)
- ✅ **Login Page** (top center)
- ✅ **Mobile & Desktop** (responsive)

### Developer Branding
- ✅ **Login Page Footer** (below login form)
- ✅ **Application Footer** (all authenticated pages)

## Visual Layout

### Login Page
```
┌────────────────────────────────┐
│                                │
│     [Customer Logo]            │
│                                │
│     MPL System                 │
│     Manual Packing Line...     │
│                                │
│     [Login Form]               │
│                                │
│     Developed by Datanimics    │
│     Technologies based on      │
│     IndustriFusion™ Platform   │
│                                │
└────────────────────────────────┘
```

### Application Header
```
┌────────────────────────────────────────┐
│ [☰] App Name        [Customer Logo]    │
└────────────────────────────────────────┘
```

### Application Footer
```
┌────────────────────────────────────────┐
│  Developed by Datanimics Technologies  │
│  based on IndustriFusion™ Platform     │
│  https://datanimics.com                │
└────────────────────────────────────────┘
```

## Customization Options

### Hide/Show Elements

**Hide Customer Branding:**
```javascript
customer: {
  enabled: false  // Customer logo won't appear
}
```

**Hide Developer Branding:**
```javascript
developer: {
  showInFooter: false,
  showInLogin: false
}
```

### Change Colors

Update theme colors in `brandingConfig.js`:
```javascript
theme: {
  primary: '#2563eb',     // Primary brand color
  secondary: '#64748b',   // Secondary color
  accent: '#8b5cf6',      // Accent color
  success: '#10b981',     // Success messages
  warning: '#f59e0b',     // Warning messages
  error: '#ef4444'        // Error messages
}
```

## Logo Best Practices

### Recommended Specifications
- **Format:** SVG (vector) or PNG with transparency
- **Width:** 120-240px
- **Height:** 32-64px
- **File Size:** < 100KB
- **Color Mode:** RGB
- **Background:** Transparent

### Logo Sizes by Location
- **Header:** 32-48px height
- **Login:** 48-64px height
- **Mobile:** Auto-adjusts, max 100px width

## Testing

After adding your logo:
1. Clear browser cache (Ctrl+Shift+R)
2. Check login page
3. Check navigation header
4. Test on mobile view
5. Verify logo loads correctly

## Troubleshooting

### Logo Not Showing
1. Check file path in `brandingConfig.js`
2. Verify file exists in `/app/frontend/public/`
3. Check browser console for errors
4. Ensure `enabled: true` in customer config

### Logo Too Large/Small
- Adjust in `CustomerLogo.js` component
- Modify `sizes` object for different breakpoints

### Logo Quality Issues
- Use SVG format for best quality
- Use PNG with 2x resolution (@2x)
- Optimize images with tools like TinyPNG

## Files Reference

**Configuration:**
- `/app/frontend/src/config/brandingConfig.js` - Main config

**Components:**
- `/app/frontend/src/components/CustomerLogo.js` - Logo component
- `/app/frontend/src/components/BrandingFooter.js` - Footer component

**Assets:**
- `/app/frontend/public/customer-logo.png` - Your logo here
- `/app/frontend/public/icon-192x192.svg` - App icon

## Support

For branding customization support:
- Check `brandingConfig.js` inline comments
- Review component source code
- Test in both mobile and desktop views
