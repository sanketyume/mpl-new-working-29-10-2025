import React, { useEffect, useRef, useState } from 'react';
import { Html5QrcodeScanner, Html5Qrcode } from 'html5-qrcode';
import { Camera, X, Smartphone } from 'lucide-react';
import { Button } from './ui/button';

const BarcodeScannerCamera = ({ onScanSuccess, onClose, scanType = 'barcode' }) => {
  const scannerRef = useRef(null);
  const [isScanning, setIsScanning] = useState(false);
  const [error, setError] = useState(null);
  const [manualInput, setManualInput] = useState('');
  const [showManualInput, setShowManualInput] = useState(false);

  useEffect(() => {
    startScanner();

    return () => {
      stopScanner();
    };
  }, []);

  const startScanner = async () => {
    try {
      setIsScanning(true);
      setError(null);

      const scanner = new Html5QrcodeScanner(
        "barcode-reader",
        {
          fps: 10,
          qrbox: { width: 250, height: 250 },
          aspectRatio: 1.0,
          supportedScanTypes: [
            Html5Qrcode.SCAN_TYPE_CAMERA
          ],
          rememberLastUsedCamera: true,
          showTorchButtonIfSupported: true,
          formatsToSupport: [
            0,  // QR_CODE
            1,  // AZTEC
            2,  // CODABAR
            3,  // CODE_39
            4,  // CODE_93
            5,  // CODE_128
            6,  // DATA_MATRIX
            7,  // MAXICODE
            8,  // ITF
            9,  // EAN_13
            10, // EAN_8
            11, // PDF_417
            12, // RSS_14
            13, // RSS_EXPANDED
            14, // UPC_A
            15, // UPC_E
            16  // UPC_EAN_EXTENSION
          ]
        },
        false
      );

      scanner.render(
        (decodedText, decodedResult) => {
          console.log('Barcode scanned:', decodedText);
          onScanSuccess(decodedText);
          stopScanner();
        },
        (errorMessage) => {
          // Scanning errors are common, only log occasionally
          // console.warn('Scan error:', errorMessage);
        }
      );

      scannerRef.current = scanner;
    } catch (err) {
      console.error('Failed to start scanner:', err);
      setError('Failed to access camera. Please check permissions.');
      setIsScanning(false);
    }
  };

  const stopScanner = () => {
    if (scannerRef.current) {
      try {
        scannerRef.current.clear();
      } catch (err) {
        console.error('Error stopping scanner:', err);
      }
      scannerRef.current = null;
    }
    setIsScanning(false);
  };

  const handleManualSubmit = (e) => {
    e.preventDefault();
    if (manualInput.trim()) {
      onScanSuccess(manualInput.trim());
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/90 flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between p-4 bg-slate-900 border-b border-slate-700">
        <div className="flex items-center gap-2">
          <Camera className="w-5 h-5 text-blue-500" />
          <h3 className="text-lg font-semibold text-white">
            Scan {scanType}
          </h3>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          className="text-white hover:bg-slate-800"
        >
          <X className="w-5 h-5" />
        </Button>
      </div>

      {/* Scanner Area */}
      <div className="flex-1 flex flex-col items-center justify-center p-4 overflow-auto">
        {error ? (
          <div className="text-center space-y-4">
            <div className="text-red-500 text-sm">{error}</div>
            <Button
              onClick={startScanner}
              className="bg-blue-600 hover:bg-blue-700"
            >
              <Camera className="w-4 h-4 mr-2" />
              Try Again
            </Button>
          </div>
        ) : (
          <div className="w-full max-w-md">
            {/* Camera Scanner */}
            <div id="barcode-reader" className="w-full rounded-lg overflow-hidden"></div>

            {/* Instructions */}
            <div className="mt-4 p-4 bg-slate-800 rounded-lg text-center">
              <p className="text-sm text-slate-300">
                Position the barcode within the frame
              </p>
              <p className="text-xs text-slate-400 mt-2">
                Supports: QR Code, Code 128, Code 39, EAN-13, and more
              </p>
            </div>

            {/* Manual Input Toggle */}
            <div className="mt-4">
              <Button
                onClick={() => setShowManualInput(!showManualInput)}
                variant="outline"
                className="w-full border-slate-700 hover:bg-slate-800"
              >
                <Smartphone className="w-4 h-4 mr-2" />
                {showManualInput ? 'Hide Manual Entry' : 'Enter Manually'}
              </Button>
            </div>

            {/* Manual Input Form */}
            {showManualInput && (
              <form onSubmit={handleManualSubmit} className="mt-4 space-y-3">
                <input
                  type="text"
                  value={manualInput}
                  onChange={(e) => setManualInput(e.target.value)}
                  placeholder={`Enter ${scanType} manually`}
                  className="w-full px-4 py-3 bg-slate-800 border border-slate-700 rounded-lg text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  autoFocus
                />
                <Button
                  type="submit"
                  className="w-full bg-blue-600 hover:bg-blue-700"
                  disabled={!manualInput.trim()}
                >
                  Submit
                </Button>
              </form>
            )}
          </div>
        )}
      </div>

      {/* Footer Tips */}
      <div className="p-4 bg-slate-900 border-t border-slate-700">
        <div className="flex items-start gap-2 text-xs text-slate-400">
          <div className="flex-shrink-0 w-1 h-1 bg-blue-500 rounded-full mt-1.5"></div>
          <p>
            Ensure good lighting and hold steady for best results
          </p>
        </div>
      </div>
    </div>
  );
};

export default BarcodeScannerCamera;
