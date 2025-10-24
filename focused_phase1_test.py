#!/usr/bin/env python3
"""
Focused Phase 1 Backend Testing
Testing specific functionality step by step to identify issues
"""

import requests
import json
import sys
from datetime import datetime

class FocusedPhase1Tester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.token = None
        self.tests_run = 0
        self.tests_passed = 0

    def log_test(self, name, success, details=""):
        """Log test result"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {name}")
        else:
            print(f"❌ {name}")
            if details:
                print(f"   Details: {details}")

    def make_request(self, method, endpoint, data=None, expected_status=200):
        """Make HTTP request with detailed error reporting"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}
        
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'

        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=10)

            print(f"   Request: {method} {endpoint}")
            print(f"   Status: {response.status_code} (expected: {expected_status})")
            
            success = response.status_code == expected_status
            response_data = {}
            
            try:
                response_data = response.json() if response.content else {}
            except:
                pass

            if not success:
                print(f"   Response: {response.text[:500]}")
                return False, response.text
            
            return True, response_data

        except Exception as e:
            print(f"   Exception: {str(e)}")
            return False, str(e)

    def authenticate(self):
        """Authenticate as operator"""
        print("🔐 Authenticating...")
        success, response = self.make_request('POST', 'auth/login', {
            "username": "operator",
            "password": "operator123"
        })
        
        if success and 'access_token' in response:
            self.token = response['access_token']
            self.log_test("Authentication", True)
            return True
        else:
            self.log_test("Authentication", False, response)
            return False

    def test_basic_api_flow(self):
        """Test basic API flow step by step"""
        print("\n🔄 Testing Basic API Flow...")
        
        # Step 1: Check available coils
        print("\n1. Checking available coils...")
        success, coils = self.make_request('GET', 'coils')
        if success and coils:
            available_coils = [c['coil_id'] for c in coils[:3]]
            print(f"   Available coils: {available_coils}")
            self.log_test("Get coils", True)
        else:
            self.log_test("Get coils", False, coils)
            return False
        
        # Step 2: Create direct start work order
        print("\n2. Creating direct start work order...")
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS15",
            "operator_id": "test-focused-operator"
        })
        
        if success and 'work_order_id' in wo_response:
            wo_id = wo_response['work_order_id']
            print(f"   Work order created: {wo_id}")
            self.log_test("Direct start packing", True)
        else:
            self.log_test("Direct start packing", False, wo_response)
            return False
        
        # Step 3: Test Step 3 execution (coil scan)
        print("\n3. Testing Step 3 execution (coil scan)...")
        test_coil = available_coils[0] if available_coils else "24AC40001"
        success, step3_response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": f"{test_coil} 3.6X1250X1500 23.6"}
        })
        
        if success:
            print(f"   Step 3 completed successfully")
            self.log_test("Step 3: Coil scan", True)
        else:
            self.log_test("Step 3: Coil scan", False, step3_response)
            return False
        
        # Step 4: Test Step 4 execution (net weight)
        print("\n4. Testing Step 4 execution (net weight)...")
        success, step4_response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 4,
            "data": {"weight": 23.6, "scale_device": "SCALE_01"}
        })
        
        if success:
            print(f"   Step 4 completed successfully")
            self.log_test("Step 4: Net weight", True)
        else:
            self.log_test("Step 4: Net weight", False, step4_response)
            return False
        
        # Step 5-7: Progress through acknowledgment steps
        print("\n5. Progressing through steps 5-7...")
        for step in range(5, 8):
            success, _ = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True}
            })
            
            if not success:
                self.log_test(f"Step {step}: Acknowledgment", False)
                return False
        
        self.log_test("Steps 5-7: Acknowledgments", True)
        
        # Step 8: Test multi-scan (tri-scan)
        print("\n6. Testing Step 8 execution (tri-scan)...")
        success, step8_response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": f"{test_coil} 3.6X1250X1500 23.6"},
                    {"type": "ID", "barcode": f"{test_coil} 3.6X1250X1500 23.6"},
                    {"type": "STATION", "barcode": "MPL1 MPS15"}
                ]
            }
        })
        
        if success:
            print(f"   Step 8 completed successfully")
            self.log_test("Step 8: Tri-scan", True)
        else:
            self.log_test("Step 8: Tri-scan", False, step8_response)
            return False
        
        # Step 9: System validation
        print("\n7. Testing Step 9 execution (system validation)...")
        success, step9_response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 9,
            "data": {"confirmation": True}
        })
        
        if success:
            print(f"   Step 9 completed successfully")
            self.log_test("Step 9: System validation", True)
        else:
            self.log_test("Step 9: System validation", False, step9_response)
        
        return True

    def test_config_values(self):
        """Test configuration values"""
        print("\n📋 Testing Configuration Values...")
        
        try:
            import sys
            sys.path.append('/app/backend')
            from config import BARCODE_UNIQUENESS, WEIGHT_TOLERANCE, SUPERVISOR_PIN
            
            # Test retention days
            retention_correct = BARCODE_UNIQUENESS["retention_days"] == 2
            self.log_test("BARCODE_UNIQUENESS.retention_days = 2", retention_correct,
                         f"Expected 2, got {BARCODE_UNIQUENESS['retention_days']}")
            
            # Test weight tolerance
            percentage_guard = WEIGHT_TOLERANCE["percentage_guard"]
            guard_correct = percentage_guard["enabled"] and percentage_guard["max_delta_percent"] == 2.0
            self.log_test("WEIGHT_TOLERANCE ±2% percentage guard", guard_correct,
                         f"Enabled: {percentage_guard['enabled']}, Max: {percentage_guard['max_delta_percent']}%")
            
            # Test supervisor PIN
            pin_correct = SUPERVISOR_PIN["default_pin"] == "0000"
            self.log_test("SUPERVISOR_PIN = '0000'", pin_correct,
                         f"Expected '0000', got '{SUPERVISOR_PIN['default_pin']}'")
            
            return retention_correct and guard_correct and pin_correct
            
        except Exception as e:
            self.log_test("Config import", False, str(e))
            return False

    def test_supervisor_functions(self):
        """Test supervisor-related functions"""
        print("\n🔐 Testing Supervisor Functions...")
        
        # Test valid PIN
        success, _ = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS16",
            "supervisor_pin": "0000",
            "reason": "Testing valid PIN"
        })
        self.log_test("Supervisor PIN validation: Valid PIN", success)
        
        # Test invalid PIN
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS16",
            "supervisor_pin": "1234",
            "reason": "Testing invalid PIN"
        }, expected_status=403)
        
        invalid_detected = success and "Invalid supervisor PIN" in str(response)
        self.log_test("Supervisor PIN validation: Invalid PIN rejected", invalid_detected)
        
        return True

    def test_barcode_uniqueness(self):
        """Test barcode uniqueness validation"""
        print("\n🔍 Testing Barcode Uniqueness...")
        
        # Create first work order
        success, wo1_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS16",
            "operator_id": "test-uniqueness-1"
        })
        
        if not success:
            self.log_test("Barcode uniqueness setup", False, "Could not create first work order")
            return False
        
        wo1_id = wo1_response['work_order_id']
        
        # First scan (should pass)
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo1_id,
            "step_number": 3,
            "data": {"scan": "24AC40001 3.6X1250X1500 23.6"}
        })
        
        self.log_test("Barcode uniqueness: First scan (unique)", success)
        
        # Create second work order
        success, wo2_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS17",
            "operator_id": "test-uniqueness-2"
        })
        
        if success:
            wo2_id = wo2_response['work_order_id']
            
            # Second scan with same barcode (should fail)
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo2_id,
                "step_number": 3,
                "data": {"scan": "24AC40001 3.6X1250X1500 23.6"}
            }, expected_status=400)
            
            duplicate_detected = success and "BARCODE DUPLICATE DETECTED" in str(response)
            self.log_test("Barcode uniqueness: Duplicate detection", duplicate_detected)
        
        return True

    def run_focused_tests(self):
        """Run focused tests"""
        print("🚀 Starting Focused Phase 1 Backend Testing")
        print("=" * 60)
        
        if not self.authenticate():
            return False
        
        test_methods = [
            self.test_config_values,
            self.test_supervisor_functions,
            self.test_basic_api_flow,
            self.test_barcode_uniqueness
        ]
        
        for test_method in test_methods:
            try:
                test_method()
            except Exception as e:
                print(f"❌ {test_method.__name__} failed with exception: {str(e)}")
        
        # Print summary
        print(f"\n{'='*60}")
        print(f"📊 Focused Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        return self.tests_passed == self.tests_run

def main():
    tester = FocusedPhase1Tester()
    success = tester.run_focused_tests()
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())