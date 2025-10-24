#!/usr/bin/env python3
"""
Step 14 Manual Data Entry Validation Test - Simple Version
Tests each scenario with a fresh work order to avoid step progression issues.
"""

import requests
import json
import sys
import random
from datetime import datetime

class Step14ValidationTester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []

    def authenticate(self):
        """Authenticate as admin for full permissions"""
        print("🔐 Authenticating as admin...")
        
        response = requests.post(
            f"{self.base_url}/auth/login",
            json={"username": "admin", "password": "admin123"},
            timeout=10
        )
        
        if response.status_code == 200:
            data = response.json()
            self.token = data.get('access_token')
            print(f"✅ Authentication successful")
            return True
        else:
            print(f"❌ Authentication failed: {response.status_code}")
            return False

    def get_headers(self):
        """Get headers with auth token"""
        return {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.token}'
        }

    def log_test(self, name, success, details=""):
        """Log test result"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {name}")
        else:
            print(f"❌ {name}")
        
        if details:
            print(f"   {details}")
        
        self.test_results.append({
            "name": name,
            "success": success,
            "details": details,
            "timestamp": datetime.now().isoformat()
        })

    def create_work_order_at_step14(self, test_name):
        """Create a fresh work order and progress it to Step 14"""
        try:
            # Create a unique test coil
            test_coil_id = f"TEST{random.randint(10000, 99999)}"
            print(f"   Creating test coil: {test_coil_id}")
            
            response = requests.post(
                f"{self.base_url}/coils/create-manual",
                json={
                    "coil_id": test_coil_id,
                    "thickness": 3.6,
                    "width": 1250.0,
                    "diameter": 1500.0,
                    "net_weight": 23.6,
                    "packing_style": "DOM1"
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"   ❌ Failed to create coil: {response.status_code}")
                return None, None
            
            # Assign to work order
            response = requests.post(
                f"{self.base_url}/work-orders/assign",
                json={"coil_ids": [test_coil_id], "mpl": "MPL3"},
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"   ❌ Failed to assign work order: {response.status_code}")
                return None, None
            
            # Get work order
            response = requests.get(
                f"{self.base_url}/work-orders",
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                return None, None
            
            work_orders = response.json()
            test_wo = None
            for wo in work_orders:
                if wo.get('coil_id') == test_coil_id and wo.get('packing_status') == 'NOT_STARTED':
                    test_wo = wo
                    break
            
            if not test_wo:
                return None, None
            
            # Find available station
            available_stations = ["MPS8", "MPS9", "MPS10", "MPS11", "MPS12", "MPS13", "MPS14", "MPS15", "MPS16", "MPS17", "MPS18", "MPS19", "MPS20"]
            station = available_stations[self.tests_run % len(available_stations)]
            
            # Start packing
            response = requests.post(
                f"{self.base_url}/packing/start",
                json={
                    "work_order_id": test_wo['id'],
                    "mpl": "MPL3",
                    "station": station,
                    "operator_id": f"test-operator-{test_name}"
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"   ❌ Failed to start packing: {response.status_code}")
                return None, None
            
            work_order_id = test_wo['id']
            coil_data = {
                'coil_id': test_coil_id,
                'thickness': 3.6,
                'width': 1250.0,
                'diameter': 1500.0,
                'net_weight': 23.6
            }
            
            # Progress through steps 3-13
            # Step 3: Coil identity scan
            coil_barcode = f"{test_coil_id} 3.6X1250.0X1500.0 23.6"
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": work_order_id,
                    "step_number": 3,
                    "data": {"scan": coil_barcode}
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"   ❌ Failed Step 3: {response.status_code}")
                return None, None
            
            # Step 4: Net weight
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": work_order_id,
                    "step_number": 4,
                    "data": {"weight": 23.6}
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"   ❌ Failed Step 4: {response.status_code}")
                return None, None
            
            # Steps 5-13: Quick progression
            for step in range(5, 14):
                if step == 8:
                    # Multi-scan step
                    step_data = {
                        "scans": [
                            {"type": "ID", "barcode": f"{test_coil_id} ID_STICKER"},
                            {"type": "STATION", "barcode": f"MPL3 {station}"},
                            {"type": "OD", "barcode": f"{test_coil_id} OD_LABEL"}
                        ]
                    }
                elif step == 9:
                    # Validation step with supervisor override
                    step_data = {"validation": True}
                    request_data = {
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": step_data,
                        "supervisor_override": {
                            "pin": "0000",
                            "reason": "Testing Step 14 validation - bypassing Step 9 validation"
                        }
                    }
                else:
                    step_data = {"confirmation": True}
                    request_data = {
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": step_data
                    }
                
                if step != 9:
                    request_data = {
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": step_data
                    }
                
                response = requests.post(
                    f"{self.base_url}/packing/execute-step",
                    json=request_data,
                    headers=self.get_headers(),
                    timeout=10
                )
                
                if response.status_code != 200:
                    print(f"   ❌ Failed Step {step}: {response.status_code}")
                    try:
                        error_detail = response.json().get('detail', 'No detail')
                        print(f"      Error: {error_detail[:200]}")
                    except:
                        pass
                    return None, None
            
            print(f"   ✅ Work order {work_order_id} ready at Step 14")
            return work_order_id, coil_data
            
        except Exception as e:
            print(f"   ❌ Error creating work order: {str(e)}")
            return None, None

    def test_step14_validation(self):
        """Test all Step 14 validation scenarios"""
        print("🚀 Starting Step 14 Manual Data Entry Validation Tests")
        print("=" * 60)
        
        # Authenticate
        if not self.authenticate():
            return False
        
        # Test scenarios
        scenarios = [
            {
                "name": "All values match exactly (should PASS)",
                "manual_data_func": lambda coil: {
                    "coilNo": coil['coil_id'],
                    "thickness": coil['thickness'],
                    "width": coil['width']
                },
                "expected_status": 200,
                "should_pass": True
            },
            {
                "name": "Coil number mismatch (should FAIL)",
                "manual_data_func": lambda coil: {
                    "coilNo": "WRONG_COIL_ID",
                    "thickness": coil['thickness'],
                    "width": coil['width']
                },
                "expected_status": 400,
                "should_pass": False,
                "expected_errors": ["🚨 MANUAL ENTRY VALIDATION FAILED", "DO NOT MATCH the coil scanned in Step 3", "COIL NUMBER MISMATCH", "cross-check what you wrote on the Metal Jacket manually"]
            },
            {
                "name": "Thickness mismatch 0.1mm (should FAIL)",
                "manual_data_func": lambda coil: {
                    "coilNo": coil['coil_id'],
                    "thickness": coil['thickness'] + 0.1,
                    "width": coil['width']
                },
                "expected_status": 400,
                "should_pass": False,
                "expected_errors": ["🚨 MANUAL ENTRY VALIDATION FAILED", "THICKNESS MISMATCH"]
            },
            {
                "name": "Width mismatch 1mm (should FAIL)",
                "manual_data_func": lambda coil: {
                    "coilNo": coil['coil_id'],
                    "thickness": coil['thickness'],
                    "width": coil['width'] + 1
                },
                "expected_status": 400,
                "should_pass": False,
                "expected_errors": ["🚨 MANUAL ENTRY VALIDATION FAILED", "WIDTH MISMATCH"]
            },
            {
                "name": "Case-insensitive coil number (should PASS)",
                "manual_data_func": lambda coil: {
                    "coilNo": coil['coil_id'].lower(),
                    "thickness": coil['thickness'],
                    "width": coil['width']
                },
                "expected_status": 200,
                "should_pass": True
            }
        ]
        
        for scenario in scenarios:
            print(f"\n📋 Testing: {scenario['name']}")
            
            # Create fresh work order at Step 14
            work_order_id, coil_data = self.create_work_order_at_step14(scenario['name'])
            
            if not work_order_id:
                self.log_test(scenario['name'], False, "Failed to create work order")
                continue
            
            # Prepare manual data
            manual_data = scenario['manual_data_func'](coil_data)
            
            # Execute Step 14
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": work_order_id,
                    "step_number": 14,
                    "data": {"manual_data": manual_data}
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            # Evaluate result
            success = response.status_code == scenario['expected_status']
            details = f"Status: {response.status_code}"
            
            if scenario['should_pass']:
                if success:
                    details += " - Validation passed as expected"
                else:
                    try:
                        error_detail = response.json().get('detail', 'No detail')
                        details += f" - Unexpected error: {error_detail[:100]}..."
                    except:
                        details += f" - Response: {response.text[:100]}..."
            else:
                # Should fail - check error message
                if success:
                    try:
                        error_detail = response.json().get('detail', '')
                        # Check for expected error message components
                        missing_components = []
                        for expected_error in scenario.get('expected_errors', []):
                            if expected_error not in error_detail:
                                missing_components.append(expected_error)
                        
                        if not missing_components:
                            details += " - Correct error message format"
                        else:
                            success = False
                            details += f" - Missing error components: {missing_components[:2]}..."  # Show first 2
                    except:
                        success = False
                        details += " - Could not parse error response"
                else:
                    try:
                        error_detail = response.json().get('detail', 'No detail')
                        details += f" - Unexpected response: {error_detail[:100]}..."
                    except:
                        details += f" - Response: {response.text[:100]}..."
            
            self.log_test(scenario['name'], success, details)
        
        # Print summary
        print(f"\n{'='*60}")
        print(f"📊 Step 14 Validation Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        all_passed = self.tests_passed == self.tests_run
        if all_passed:
            print(f"\n✅ All Step 14 validation tests passed!")
        else:
            failed_tests = [result['name'] for result in self.test_results if not result['success']]
            print(f"\n❌ Failed tests: {', '.join(failed_tests)}")
        
        return all_passed

def main():
    tester = Step14ValidationTester()
    success = tester.test_step14_validation()
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())