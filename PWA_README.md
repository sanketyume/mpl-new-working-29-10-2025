# Progressive Web App (PWA) - Mobile Application

## Overview
This application is now a **Progressive Web App (PWA)** that works on Android mobile and tablet devices with full camera integration for barcode scanning and photo capture.

## Features

### 📱 Mobile Responsive Design
- **Mobile-first responsive UI** optimized for phones and tablets
- **Touch-friendly interface** with 44px minimum tap targets
- **Responsive breakpoints**:
  - Mobile: <768px
  - Tablet: 768px-1024px
  - Desktop: >1024px

### 📷 Camera Integration

#### Barcode Scanning
- **Device camera barcode scanner** using html5-qrcode library
- Supports multiple barcode formats:
  - QR Code
  - Code 128, Code 39, Code 93
  - EAN-13, EAN-8
  - UPC-A, UPC-E
  - PDF417, Data Matrix
  - And more...
- **Manual entry fallback** for cases where camera scanning fails
- **Front and back camera support**
- **Torch/flashlight support** (if device supports it)

#### Photo Capture
- **Device camera photo capture** using react-webcam
- **Front/back camera toggle**
- **Retake functionality** before submission
- **Gallery upload option** as alternative
- **Immediate upload** after capture

### 🔧 PWA Features

#### Installability
- **Add to Home Screen** on Android devices
- **Standalone app mode** (no browser UI when installed)
- **Smart install prompt** with 7-day dismissal period
- **App icons** and splash screens

#### Offline Support
- **Service Worker** for offline functionality
- **Asset caching** for faster load times
- **Background sync** capability (for future enhancements)

#### App-like Experience
- **Full-screen mode** when installed
- **iOS safe area support** (notches, rounded corners)
- **Android navigation bar handling**
- **Custom theme color** (#1e293b - slate)

## Installation Instructions

### For Users (Android/Tablet)

1. **Open in Chrome/Edge Browser**
   - Visit the application URL in Chrome or Edge browser
   - Must use Chrome or Edge for PWA installation

2. **Install the App**
   - You'll see an "Install" banner at the bottom
   - Tap "Install" button
   - Or tap the browser menu (⋮) → "Add to Home screen"

3. **Launch from Home Screen**
   - App icon will appear on your home screen
   - Tap to launch in standalone mode
   - Works like a native app!

### For Developers

#### Dependencies Installed
```json
{
  "html5-qrcode": "^2.3.8",
  "react-webcam": "^7.2.0",
  "workbox-webpack-plugin": "^7.3.0"
}
```

#### Key Files
- `/frontend/public/manifest.json` - PWA manifest configuration
- `/frontend/public/service-worker.js` - Service worker for caching
- `/frontend/src/serviceWorkerRegistration.js` - Service worker registration
- `/frontend/src/components/BarcodeScannerCamera.js` - Barcode scanner component
- `/frontend/src/components/MobileCameraCapture.js` - Photo capture component
- `/frontend/src/components/PWAInstallPrompt.js` - Install prompt UI
- `/frontend/src/mobile.css` - Mobile-specific styles

## Usage in 27-Step Workflow

### Barcode Scanning Steps
For steps requiring barcode scans (Steps 2, 3, 8, 15, 20, 23):

1. **On Mobile**: A camera icon button appears next to the input field
2. **Tap the camera button** to open the barcode scanner
3. **Position the barcode** within the camera frame
4. **Auto-detection** will capture the barcode
5. **Manual entry** available if camera scan fails

### Photo Capture Steps
For photo steps (Steps 10, 17, 26):

1. **On Mobile**: "Capture Photo with Camera" button appears
2. **Tap the button** to open camera
3. **Position the subject** within the guide frame
4. **Tap capture button** (large white circle)
5. **Review photo** and tap "Use Photo" or "Retake"
6. **Photo uploads immediately** to the server
7. **Alternative**: "Select from gallery" option available

### Desktop Experience
- Desktop users continue to use text input and file upload
- Camera buttons only appear on mobile devices
- All functionality remains backward compatible

## Technical Details

### Service Worker Caching Strategy
- **Cache-first** for static assets (HTML, CSS, JS)
- **Network-first** for API calls
- **Offline fallback** for network errors

### Camera Permissions
The app requires camera permissions for:
- Barcode scanning
- Photo capture

Permissions are requested when user taps camera buttons.

### Browser Compatibility
- ✅ Chrome/Edge (Android) - Full PWA support
- ✅ Firefox (Android) - Full PWA support
- ✅ Samsung Internet - Full PWA support
- ⚠️ Safari (iOS) - Partial PWA support (requires "Add to Home Screen")

### Performance Optimizations
- **Lazy loading** of camera components
- **Image compression** before upload
- **Responsive images** for different screen sizes
- **Touch gesture optimization**

## Testing

### Testing on Mobile Device

1. **Connect to Network**
   - Ensure mobile device is on same network as development server
   - Or use ngrok/similar for external access

2. **Open in Chrome**
   - Navigate to app URL in Chrome browser
   - Accept camera permissions when prompted

3. **Test Barcode Scanning**
   - Go to Step 2 or Step 3
   - Tap camera icon
   - Scan a barcode
   - Verify it populates the input field

4. **Test Photo Capture**
   - Go to Step 10
   - Tap "Capture Photo with Camera"
   - Take a photo
   - Verify it uploads successfully

5. **Test PWA Installation**
   - Look for install banner at bottom
   - Tap "Install"
   - Verify app appears on home screen
   - Launch from home screen
   - Verify standalone mode (no browser UI)

### Testing Offline Mode
1. Install the app as PWA
2. Enable airplane mode
3. Launch app from home screen
4. Verify cached pages load
5. API calls will fail gracefully

## Troubleshooting

### Camera Not Working
- **Check permissions**: Settings → Apps → [App Name] → Permissions → Camera
- **Try different camera**: Use front/back toggle button
- **Use manual entry**: Fallback option always available

### Install Prompt Not Showing
- Already installed as PWA
- Recently dismissed (wait 7 days)
- Browser doesn't support PWA (use Chrome/Edge)
- Not using HTTPS (required for PWA)

### Barcode Not Scanning
- Ensure good lighting
- Hold steady for 2-3 seconds
- Try different angles
- Check barcode is supported format
- Use manual entry as fallback

### App Not Loading Offline
- Service worker may not be registered
- Clear cache and reinstall
- Check service worker in DevTools

## Future Enhancements

### Planned Features
- 🔔 **Push notifications** for work order updates
- 📊 **Offline data sync** for field work
- 🎨 **Dark mode** for low-light environments
- 🔍 **Advanced barcode formats** (postal codes, etc.)
- 📸 **Multi-photo batch capture**
- 🎯 **AR barcode highlighting**

### Integration Opportunities
- Bluetooth barcode scanner support
- NFC tag reading
- GPS location tagging for photos
- Biometric authentication

## Support

For issues or questions about the PWA features:
1. Check browser console for errors
2. Verify camera permissions granted
3. Test on latest Chrome/Edge version
4. Clear cache and reinstall if needed

## References

- [PWA Documentation](https://web.dev/progressive-web-apps/)
- [html5-qrcode GitHub](https://github.com/mebjas/html5-qrcode)
- [react-webcam GitHub](https://github.com/mozmorris/react-webcam)
- [Service Worker API](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API)
