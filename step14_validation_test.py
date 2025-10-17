#!/usr/bin/env python3
"""
Step 14 Manual Data Entry Validation Test
Tests the updated validation logic for Step 14 manual data entry against coil data from Step 3.
"""

import requests
import json
import sys
from datetime import datetime

class Step14ValidationTester:
    def __init__(self, base_url="https://mpl-validation.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        self.work_order_id = None
        self.coil_data = None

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

    def setup_test_environment(self):
        """Set up a work order that reaches Step 14"""
        print("\n🔧 Setting up test environment...")
        
        # 1. Create a fresh test coil
        import random
        test_coil_id = f"TEST{random.randint(10000, 99999)}"
        print(f"   Creating fresh test coil: {test_coil_id}...")
        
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
            print(f"❌ Failed to create test coil: {response.status_code}")
            try:
                error_detail = response.json().get('detail', 'No detail')
                print(f"   Error: {error_detail}")
            except:
                print(f"   Response: {response.text[:200]}")
            return False
        
        # 2. Assign the coil to a work order
        print("   Assigning coil to work order...")
        response = requests.post(
            f"{self.base_url}/work-orders/assign",
            json={"coil_ids": [test_coil_id], "mpl": "MPL2"},
            headers=self.get_headers(),
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ Failed to assign work order: {response.status_code}")
            return False
        
        # 3. Get the work order
        print("   Getting work order...")
        response = requests.get(
            f"{self.base_url}/work-orders",
            headers=self.get_headers(),
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ Failed to get work orders: {response.status_code}")
            return False
        
        work_orders = response.json()
        test_wo = None
        for wo in work_orders:
            if wo.get('coil_id') == test_coil_id and wo.get('packing_status') == 'NOT_STARTED':
                test_wo = wo
                break
        
        if not test_wo:
            print("❌ Could not find assigned work order")
            return False
        
        # Store coil data for testing
        self.coil_data = {
            'coil_id': test_coil_id,
            'thickness': 3.6,
            'width': 1250.0,
            'diameter': 1500.0,
            'net_weight': 23.6
        }
        print(f"   Using test coil: {test_coil_id} (Thickness: 3.6mm, Width: 1250.0mm)")
        
        # 4. Start packing
        print("   Starting packing...")
        response = requests.post(
            f"{self.base_url}/packing/start",
            json={
                "work_order_id": test_wo['id'],
                "mpl": "MPL2",
                "station": "MPS1",
                "operator_id": "test-operator-step14"
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ Failed to start packing: {response.status_code}")
            try:
                error_detail = response.json().get('detail', 'No detail')
                print(f"   Error: {error_detail}")
            except:
                print(f"   Response: {response.text[:200]}")
            return False
        
        self.work_order_id = test_wo['id']
        print(f"   Started packing with work order: {self.work_order_id}")
        
        # 2. Start direct packing
        print("   Starting direct packing...")
        response = requests.post(
            f"{self.base_url}/packing/direct-start",
            json={
                "mpl": "MPL2",
                "station": "MPS1",
                "operator_id": "test-operator-step14"
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ Failed to start direct packing: {response.status_code}")
            try:
                error_detail = response.json().get('detail', 'No detail')
                print(f"   Error: {error_detail}")
            except:
                print(f"   Response: {response.text[:200]}")
            return False
        
        self.work_order_id = response.json().get('work_order_id')
        print(f"   Created work order: {self.work_order_id}")
        
        # 6. Progress through steps 3-13 to reach Step 14
        print("   Progressing through steps 3-13...")
        
        # Step 3: Coil identity scan (with supervisor override for duplicate barcode)
        coil_barcode = f"{test_coil['coil_id']} {test_coil['thickness']}X{test_coil['width']}X{test_coil['diameter']} {test_coil['net_weight']}"
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 3,
                "data": {"scan": coil_barcode},
                "supervisor_override": {
                    "pin": "0000",
                    "reason": "Testing Step 14 validation - bypassing duplicate barcode check"
                }
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ Failed Step 3: {response.status_code}")
            try:
                error_detail = response.json().get('detail', 'No detail')
                print(f"   Error: {error_detail}")
            except:
                print(f"   Response: {response.text[:200]}")
            return False
        
        # Step 4: Net weight
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 4,
                "data": {"weight": test_coil['net_weight']}
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"❌ Failed Step 4: {response.status_code}")
            return False
        
        # Steps 5-13: Simple confirmations or multi-scan steps
        for step in range(5, 14):
            if step == 8:
                # Multi-scan step: ID + Station + OD
                step_data = {
                    "scans": [
                        {"type": "ID", "barcode": f"{test_coil['coil_id']} ID_STICKER"},
                        {"type": "STATION", "barcode": "MPL1 MPS1"},
                        {"type": "OD", "barcode": f"{test_coil['coil_id']} OD_LABEL"}
                    ]
                }
            elif step == 9:
                # Validation step
                step_data = {"validation": True}
            else:
                # Simple confirmation
                step_data = {"confirmation": True}
            
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": self.work_order_id,
                    "step_number": step,
                    "data": step_data
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"❌ Failed Step {step}: {response.status_code}")
                try:
                    error_detail = response.json().get('detail', 'No detail')
                    print(f"   Error: {error_detail}")
                except:
                    print(f"   Response: {response.text[:200]}")
                return False
        
        print("✅ Test environment setup complete - Ready for Step 14 testing")
        return True

    def test_scenario_1_all_match_exact(self):
        """Scenario 1: All values match exactly (should succeed)"""
        print("\n📋 Testing Scenario 1: All values match exactly")
        
        manual_data = {
            "coilNo": self.coil_data['coil_id'],  # Exact case match
            "thickness": self.coil_data['thickness'],  # Exact match
            "width": self.coil_data['width']  # Exact match
        }
        
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {"manual_data": manual_data}
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        success = response.status_code == 200
        details = f"Status: {response.status_code}"
        if success:
            details += " - All values matched, validation passed"
        else:
            try:
                error_detail = response.json().get('detail', 'No detail')
                details += f" - Error: {error_detail[:100]}..."
            except:
                details += f" - Response: {response.text[:100]}..."
        
        self.log_test("Scenario 1: All values match exactly", success, details)
        return success

    def test_scenario_2_coil_number_mismatch(self):
        """Scenario 2: Coil number mismatch (should fail)"""
        print("\n📋 Testing Scenario 2: Coil number mismatch")
        
        # Reset to Step 14 by creating new work order
        if not self.setup_fresh_work_order_for_step14():
            self.log_test("Scenario 2: Coil number mismatch", False, "Failed to setup fresh work order")
            return False
        
        manual_data = {
            "coilNo": "WRONG_COIL_ID",  # Different coil number
            "thickness": self.coil_data['thickness'],
            "width": self.coil_data['width']
        }
        
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {"manual_data": manual_data}
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        success = response.status_code == 400
        details = f"Status: {response.status_code}"
        
        if success:
            try:
                error_detail = response.json().get('detail', '')
                # Check for required error message components
                has_validation_failed = "🚨 MANUAL ENTRY VALIDATION FAILED" in error_detail
                has_mismatch_message = "DO NOT MATCH the coil scanned in Step 3" in error_detail
                has_cross_check = "cross-check what you wrote on the Metal Jacket manually" in error_detail
                has_coil_mismatch = "COIL NUMBER MISMATCH" in error_detail
                
                if has_validation_failed and has_mismatch_message and has_cross_check and has_coil_mismatch:
                    details += " - Correct error message format"
                else:
                    success = False
                    details += f" - Missing error message components: validation_failed={has_validation_failed}, mismatch_message={has_mismatch_message}, cross_check={has_cross_check}, coil_mismatch={has_coil_mismatch}"
            except:
                success = False
                details += " - Could not parse error response"
        else:
            try:
                error_detail = response.json().get('detail', 'No detail')
                details += f" - Unexpected response: {error_detail[:100]}..."
            except:
                details += f" - Response: {response.text[:100]}..."
        
        self.log_test("Scenario 2: Coil number mismatch", success, details)
        return success

    def test_scenario_3_thickness_mismatch(self):
        """Scenario 3: Thickness mismatch (should fail)"""
        print("\n📋 Testing Scenario 3: Thickness mismatch")
        
        # Reset to Step 14
        if not self.setup_fresh_work_order_for_step14():
            self.log_test("Scenario 3: Thickness mismatch", False, "Failed to setup fresh work order")
            return False
        
        manual_data = {
            "coilNo": self.coil_data['coil_id'],
            "thickness": self.coil_data['thickness'] + 0.1,  # 0.1mm difference
            "width": self.coil_data['width']
        }
        
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {"manual_data": manual_data}
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        success = response.status_code == 400
        details = f"Status: {response.status_code}"
        
        if success:
            try:
                error_detail = response.json().get('detail', '')
                has_thickness_mismatch = "THICKNESS MISMATCH" in error_detail
                has_validation_failed = "🚨 MANUAL ENTRY VALIDATION FAILED" in error_detail
                
                if has_thickness_mismatch and has_validation_failed:
                    details += " - Correct thickness mismatch error"
                else:
                    success = False
                    details += f" - Missing thickness error components: thickness_mismatch={has_thickness_mismatch}, validation_failed={has_validation_failed}"
            except:
                success = False
                details += " - Could not parse error response"
        else:
            try:
                error_detail = response.json().get('detail', 'No detail')
                details += f" - Unexpected response: {error_detail[:100]}..."
            except:
                details += f" - Response: {response.text[:100]}..."
        
        self.log_test("Scenario 3: Thickness mismatch (0.1mm difference)", success, details)
        return success

    def test_scenario_4_width_mismatch(self):
        """Scenario 4: Width mismatch (should fail)"""
        print("\n📋 Testing Scenario 4: Width mismatch")
        
        # Reset to Step 14
        if not self.setup_fresh_work_order_for_step14():
            self.log_test("Scenario 4: Width mismatch", False, "Failed to setup fresh work order")
            return False
        
        manual_data = {
            "coilNo": self.coil_data['coil_id'],
            "thickness": self.coil_data['thickness'],
            "width": self.coil_data['width'] + 1  # 1mm difference
        }
        
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {"manual_data": manual_data}
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        success = response.status_code == 400
        details = f"Status: {response.status_code}"
        
        if success:
            try:
                error_detail = response.json().get('detail', '')
                has_width_mismatch = "WIDTH MISMATCH" in error_detail
                has_validation_failed = "🚨 MANUAL ENTRY VALIDATION FAILED" in error_detail
                
                if has_width_mismatch and has_validation_failed:
                    details += " - Correct width mismatch error"
                else:
                    success = False
                    details += f" - Missing width error components: width_mismatch={has_width_mismatch}, validation_failed={has_validation_failed}"
            except:
                success = False
                details += " - Could not parse error response"
        else:
            try:
                error_detail = response.json().get('detail', 'No detail')
                details += f" - Unexpected response: {error_detail[:100]}..."
            except:
                details += f" - Response: {response.text[:100]}..."
        
        self.log_test("Scenario 4: Width mismatch (1mm difference)", success, details)
        return success

    def test_scenario_5_case_insensitive_coil_number(self):
        """Scenario 5: Case-insensitive coil number (should succeed)"""
        print("\n📋 Testing Scenario 5: Case-insensitive coil number")
        
        # Reset to Step 14
        if not self.setup_fresh_work_order_for_step14():
            self.log_test("Scenario 5: Case-insensitive coil number", False, "Failed to setup fresh work order")
            return False
        
        # Convert coil ID to different case
        original_coil_id = self.coil_data['coil_id']
        different_case_coil_id = original_coil_id.lower() if original_coil_id.isupper() else original_coil_id.upper()
        
        manual_data = {
            "coilNo": different_case_coil_id,  # Different case
            "thickness": self.coil_data['thickness'],
            "width": self.coil_data['width']
        }
        
        response = requests.post(
            f"{self.base_url}/packing/execute-step",
            json={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {"manual_data": manual_data}
            },
            headers=self.get_headers(),
            timeout=10
        )
        
        success = response.status_code == 200
        details = f"Status: {response.status_code}, Original: {original_coil_id}, Entered: {different_case_coil_id}"
        
        if success:
            details += " - Case-insensitive validation passed"
        else:
            try:
                error_detail = response.json().get('detail', 'No detail')
                details += f" - Error: {error_detail[:100]}..."
            except:
                details += f" - Response: {response.text[:100]}..."
        
        self.log_test("Scenario 5: Case-insensitive coil number", success, details)
        return success

    def setup_fresh_work_order_for_step14(self):
        """Create a fresh work order and progress it to Step 14"""
        try:
            # Create direct start work order
            response = requests.post(
                f"{self.base_url}/packing/direct-start",
                json={
                    "mpl": "MPL2",
                    "station": f"MPS{self.tests_run % 10 + 1}",  # Use different stations
                    "operator_id": f"test-operator-{self.tests_run}"
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                return False
            
            self.work_order_id = response.json().get('work_order_id')
            
            # Progress through steps 3-13
            # Step 3: Coil identity scan (with supervisor override for duplicate barcode)
            coil_barcode = f"{self.coil_data['coil_id']} {self.coil_data['thickness']}X{self.coil_data['width']}X{self.coil_data['diameter']} {self.coil_data['net_weight']}"
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": self.work_order_id,
                    "step_number": 3,
                    "data": {"scan": coil_barcode},
                    "supervisor_override": {
                        "pin": "0000",
                        "reason": "Testing Step 14 validation - bypassing duplicate barcode check"
                    }
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                return False
            
            # Step 4: Net weight
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": self.work_order_id,
                    "step_number": 4,
                    "data": {"weight": self.coil_data['net_weight']}
                },
                headers=self.get_headers(),
                timeout=10
            )
            
            if response.status_code != 200:
                return False
            
            # Steps 5-13: Quick progression
            for step in range(5, 14):
                if step == 8:
                    # Multi-scan step
                    step_data = {
                        "scans": [
                            {"type": "ID", "barcode": f"{self.coil_data['coil_id']} ID_STICKER"},
                            {"type": "STATION", "barcode": f"MPL2 MPS{self.tests_run % 10 + 1}"},
                            {"type": "OD", "barcode": f"{self.coil_data['coil_id']} OD_LABEL"}
                        ]
                    }
                elif step == 9:
                    step_data = {"validation": True}
                else:
                    step_data = {"confirmation": True}
                
                response = requests.post(
                    f"{self.base_url}/packing/execute-step",
                    json={
                        "work_order_id": self.work_order_id,
                        "step_number": step,
                        "data": step_data
                    },
                    headers=self.get_headers(),
                    timeout=10
                )
                
                if response.status_code != 200:
                    return False
            
            return True
            
        except Exception as e:
            print(f"   Error setting up fresh work order: {str(e)}")
            return False

    def run_all_tests(self):
        """Run all Step 14 validation tests"""
        print("🚀 Starting Step 14 Manual Data Entry Validation Tests")
        print("=" * 60)
        
        # Authenticate
        if not self.authenticate():
            return False
        
        # Setup test environment
        if not self.setup_test_environment():
            return False
        
        # Run test scenarios
        test_results = []
        
        test_results.append(self.test_scenario_1_all_match_exact())
        test_results.append(self.test_scenario_2_coil_number_mismatch())
        test_results.append(self.test_scenario_3_thickness_mismatch())
        test_results.append(self.test_scenario_4_width_mismatch())
        test_results.append(self.test_scenario_5_case_insensitive_coil_number())
        
        # Print summary
        print(f"\n{'='*60}")
        print(f"📊 Step 14 Validation Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        all_passed = all(test_results)
        if all_passed:
            print(f"\n✅ All Step 14 validation tests passed!")
        else:
            failed_tests = [result['name'] for result in self.test_results if not result['success']]
            print(f"\n❌ Failed tests: {', '.join(failed_tests)}")
        
        return all_passed

def main():
    tester = Step14ValidationTester()
    success = tester.run_all_tests()
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())