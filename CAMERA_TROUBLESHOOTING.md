# Camera Troubleshooting Guide

## "Failed to access camera. Please check permissions" Error

### Quick Fix Steps:

#### 1. **Grant Camera Permission in Browser**

**Chrome/Edge:**
1. Click the camera icon (🎥) or lock icon (🔒) in the address bar
2. Find "Camera" in the dropdown
3. Change from "Block" to "Allow"
4. Reload the page (F5 or Ctrl+R)

**Firefox:**
1. Click the camera icon in the address bar
2. Select "Allow" for camera access
3. Check "Remember this decision"
4. Reload the page

**Safari:**
1. Go to Safari → Settings → Websites → Camera
2. Find your site in the list
3. Change to "Allow"
4. Reload the page

#### 2. **Check System Camera Access**

**Windows:**
1. Settings → Privacy & Security → Camera
2. Ensure "Camera access" is ON
3. Ensure "Let apps access your camera" is ON
4. Ensure your browser is allowed

**Mac:**
1. System Preferences → Security & Privacy → Camera
2. Check the box next to your browser (Chrome/Firefox/Safari)
3. Restart browser

**Linux:**
1. Check camera is detected: `ls /dev/video*`
2. Check permissions: Browser needs access to video device
3. May need to add user to `video` group

#### 3. **Close Competing Applications**

Camera can only be used by one application at a time:
- Close Zoom, Teams, Skype
- Close other browser tabs using camera
- Close Slack, Discord (if using camera)
- Restart browser after closing apps

#### 4. **Check HTTPS Connection**

Camera API requires secure context:
- ✅ HTTPS sites work
- ✅ localhost works
- ❌ HTTP sites blocked (security)

Your app URL should start with `https://` or be `localhost`

#### 5. **Test Camera Works**

Visit: https://webcamtests.com/
- If camera works there but not in app → Permission issue
- If camera doesn't work there → Hardware/driver issue

### Common Error Messages:

**"Camera permission denied"**
→ Browser blocked camera access
→ Fix: Follow Step 1 above

**"No camera found"**
→ No camera connected or camera driver issue
→ Fix: Connect webcam, check device manager

**"Camera is in use by another application"**
→ Another app is using the camera
→ Fix: Close other apps using camera

**"Camera requires HTTPS"**
→ Accessing over insecure HTTP
→ Fix: Use HTTPS URL or localhost

**"NotReadableError" or "TrackStartError"**
→ Camera hardware issue or permission problem
→ Fix: Restart computer, check drivers

### Browser-Specific Issues:

**Chrome/Edge:**
- Go to `chrome://settings/content/camera`
- Check site permissions
- Clear and re-grant

**Firefox:**
- Go to `about:preferences#privacy`
- Scroll to "Permissions" → "Camera"
- Check allowed sites

**Safari:**
- Requires macOS 10.14+ for camera API
- Check Safari → Preferences → Websites → Camera

### Fallback Options:

If camera still doesn't work, use:

**For Barcode Scanning:**
- ✅ Manual keyboard entry (always available)
- ✅ Upload barcode image from file

**For Photo Capture:**
- ✅ Upload from gallery/files
- ✅ Take photo with phone, transfer to desktop

### Advanced Troubleshooting:

#### Check Browser Console:

1. Press F12 to open DevTools
2. Go to "Console" tab
3. Look for camera-related errors
4. Share error message with support

#### Test Camera Permissions:

Run in browser console:
```javascript
navigator.mediaDevices.getUserMedia({ video: true })
  .then(stream => {
    console.log('✅ Camera access granted');
    stream.getTracks().forEach(track => track.stop());
  })
  .catch(err => {
    console.error('❌ Camera error:', err.name, err.message);
  });
```

#### Check Camera Devices:

```javascript
navigator.mediaDevices.enumerateDevices()
  .then(devices => {
    const cameras = devices.filter(d => d.kind === 'videoinput');
    console.log('Cameras found:', cameras.length);
    cameras.forEach(c => console.log(c.label));
  });
```

### Still Not Working?

**Desktop Users:**
- Try using mobile device instead
- Use manual entry or file upload
- Check if webcam light turns on (indicates permission granted but software issue)

**Mobile Users:**
- Check if camera works in other apps
- Clear browser cache and reload
- Try different browser (Chrome vs Safari)
- Check phone's Settings → App Permissions → Camera

### Prevention Tips:

1. **Always use HTTPS** in production
2. **Grant permissions** when first prompted
3. **Don't have multiple tabs** using camera
4. **Keep browser updated** for latest camera API support
5. **Test on different devices** before deployment

### Contact Support:

If none of these work, provide:
1. Browser name and version
2. Operating system
3. Error message from console (F12)
4. Screenshot of permission settings
5. Whether camera works on webcamtests.com

---

## Quick Reference:

✅ **Camera works on webcamtests.com** → Permission issue
❌ **Camera doesn't work anywhere** → Hardware issue
🔒 **HTTPS required** → Use https:// or localhost
🎥 **One app at a time** → Close Zoom, Teams, etc.
🔄 **After fixing** → Always reload page (F5)
