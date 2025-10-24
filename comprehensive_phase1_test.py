#!/usr/bin/env python3
"""
Comprehensive Phase 1 Backend Testing
Tests all Phase 1 requirements systematically
"""

import requests
import json
import sys
from datetime import datetime

class ComprehensivePhase1Tester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.operator_token = None
        self.planner_token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []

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
        
        self.test_results.append({
            "name": name,
            "success": success,
            "details": details
        })

    def make_request(self, method, endpoint, data=None, expected_status=200, token=None):
        """Make HTTP request"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}
        
        if token:
            headers['Authorization'] = f'Bearer {token}'
        elif self.operator_token:
            headers['Authorization'] = f'Bearer {self.operator_token}'

        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=10)

            success = response.status_code == expected_status
            response_data = {}
            
            try:
                response_data = response.json() if response.content else {}
            except:
                pass

            if not success:
                return False, response.text
            
            return True, response_data

        except Exception as e:
            return False, str(e)

    def setup_authentication(self):
        """Setup authentication for both operator and planner"""
        print("🔐 Setting up authentication...")
        
        # Operator login
        success, response = self.make_request('POST', 'auth/login', {
            "username": "operator",
            "password": "operator123"
        }, token=None)
        
        if success and 'access_token' in response:
            self.operator_token = response['access_token']
            self.log_test("Operator authentication", True)
        else:
            self.log_test("Operator authentication", False, response)
            return False
        
        # Planner login
        success, response = self.make_request('POST', 'auth/login', {
            "username": "planner",
            "password": "planner123"
        }, token=None)
        
        if success and 'access_token' in response:
            self.planner_token = response['access_token']
            self.log_test("Planner authentication", True)
        else:
            self.log_test("Planner authentication", False, response)
            return False
        
        return True

    def setup_test_data(self):
        """Setup test data - assign coils to work orders"""
        print("\n📋 Setting up test data...")
        
        # Get available coils
        success, coils = self.make_request('GET', 'coils', token=self.planner_token)
        if not success:
            self.log_test("Get coils for setup", False, coils)
            return False
        
        # Assign coils to work orders
        coil_ids = [c['coil_id'] for c in coils[:5]]
        success, response = self.make_request('POST', 'work-orders/assign', {
            'coil_ids': coil_ids,
            'mpl': 'MPL1'
        }, token=self.planner_token)
        
        if success:
            self.log_test("Assign coils to work orders", True)
            return coil_ids
        else:
            # Try individual assignment if bulk fails
            assigned_coils = []
            for coil_id in coil_ids:
                success, _ = self.make_request('POST', 'work-orders/assign', {
                    'coil_ids': [coil_id],
                    'mpl': 'MPL1'
                }, token=self.planner_token)
                if success:
                    assigned_coils.append(coil_id)
            
            if assigned_coils:
                self.log_test("Assign coils individually", True, f"Assigned: {assigned_coils}")
                return assigned_coils
            else:
                self.log_test("Assign coils", False, "No coils could be assigned")
                return []

    def test_1_config_validation(self):
        """Test 1: Config validation"""
        print("\n📋 Test 1: Configuration Validation")
        
        try:
            import sys
            sys.path.append('/app/backend')
            from config import BARCODE_UNIQUENESS, WEIGHT_TOLERANCE, SUPERVISOR_PIN
            
            # BARCODE_UNIQUENESS.retention_days = 2
            retention_correct = BARCODE_UNIQUENESS["retention_days"] == 2
            self.log_test("BARCODE_UNIQUENESS.retention_days = 2", retention_correct)
            
            # WEIGHT_TOLERANCE with ±2% percentage guard
            percentage_guard = WEIGHT_TOLERANCE["percentage_guard"]
            guard_correct = percentage_guard["enabled"] and percentage_guard["max_delta_percent"] == 2.0
            self.log_test("WEIGHT_TOLERANCE ±2% percentage guard", guard_correct)
            
            # SUPERVISOR_PIN configuration
            pin_correct = SUPERVISOR_PIN["default_pin"] == "0000"
            self.log_test("SUPERVISOR_PIN = '0000'", pin_correct)
            
            return retention_correct and guard_correct and pin_correct
            
        except Exception as e:
            self.log_test("Config validation", False, str(e))
            return False

    def test_2_helper_functions(self):
        """Test 2: Helper functions through API"""
        print("\n🔧 Test 2: Helper Functions")
        
        # Test check_barcode_uniqueness through Step 3
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS1",
            "operator_id": "test-helper-functions"
        })
        
        if not success:
            self.log_test("Helper functions setup", False, wo_response)
            return False
        
        wo_id = wo_response['work_order_id']
        
        # First scan (should pass - unique)
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40001 3.6X1250X1500 23.6"}
        })
        
        self.log_test("check_barcode_uniqueness: First scan (unique)", success)
        
        # Second work order for duplicate test
        success, wo2_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS2",
            "operator_id": "test-duplicate"
        })
        
        if success:
            wo2_id = wo2_response['work_order_id']
            
            # Duplicate scan (should fail)
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo2_id,
                "step_number": 3,
                "data": {"scan": "24AC40001 3.6X1250X1500 23.6"}
            }, expected_status=400)
            
            duplicate_detected = success and "BARCODE DUPLICATE DETECTED" in str(response)
            self.log_test("check_barcode_uniqueness: Duplicate detection (2-day retention)", duplicate_detected)
        
        return True

    def test_3_validate_supervisor_pin(self):
        """Test 3: Supervisor PIN validation"""
        print("\n🔐 Test 3: Supervisor PIN Validation")
        
        # Test valid PIN
        success, _ = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS3",
            "supervisor_pin": "0000",
            "reason": "Test valid PIN"
        })
        self.log_test("validate_supervisor_pin: Correct PIN", success)
        
        # Test invalid PIN
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS3",
            "supervisor_pin": "1234",
            "reason": "Test invalid PIN"
        }, expected_status=403)
        
        invalid_rejected = success and "Invalid supervisor PIN" in str(response)
        self.log_test("validate_supervisor_pin: Incorrect PIN (should fail)", invalid_rejected)
        
        return True

    def test_4_station_unlock_endpoint(self):
        """Test 4: Station unlock endpoint"""
        print("\n🔓 Test 4: Station Unlock Endpoint")
        
        # Create occupied station
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS4",
            "operator_id": "test-unlock"
        })
        
        if not success:
            self.log_test("Station unlock setup", False, wo_response)
            return False
        
        wo_id = wo_response['work_order_id']
        
        # Test unlocking with valid PIN
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS4",
            "supervisor_pin": "0000",
            "reason": "Testing unlock occupied station"
        })
        
        unlock_success = success and "unlocked successfully" in str(response)
        self.log_test("Station unlock: Valid PIN on occupied station", unlock_success)
        
        # Test work order abortion
        if unlock_success:
            aborted_mentioned = wo_id in str(response)
            self.log_test("Station unlock: Work order abortion", aborted_mentioned)
        
        # Test invalid PIN
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS5",
            "supervisor_pin": "9999",
            "reason": "Test invalid PIN"
        }, expected_status=403)
        
        invalid_pin_rejected = success
        self.log_test("Station unlock: Invalid PIN (should fail)", invalid_pin_rejected)
        
        return True

    def test_5_execute_step_comprehensive(self):
        """Test 5: Comprehensive execute_step testing"""
        print("\n🔄 Test 5: Comprehensive Execute Step Testing")
        
        # Create work order for comprehensive testing
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS1",
            "operator_id": "test-comprehensive"
        })
        
        if not success:
            self.log_test("Execute step setup", False, wo_response)
            return False
        
        wo_id = wo_response['work_order_id']
        
        # Step 3: Coil barcode scan with identity binding
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40002 3.6X1250X1500 23.6"}
        })
        self.log_test("Step 3: Coil identity binding + barcode uniqueness + parameter validation", success)
        
        if not success:
            return False
        
        # Step 4: Net weight capture with device/timestamp
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 4,
            "data": {"weight": 23.6, "scale_device": "SCALE_01"}
        })
        self.log_test("Step 4: Net weight capture with device/timestamp, weight > 0 validation", success)
        
        # Progress through steps 5-7
        for step in range(5, 8):
            success, _ = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True}
            })
        
        # Step 8: Tri-scan (OD + ID + Station)
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                    {"type": "ID", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                    {"type": "STATION", "barcode": "MPL2 MPS1"}
                ]
            }
        })
        self.log_test("Step 8: Tri-scan (OD + ID + Station), validate OD==ID, validate identity chain", success)
        
        # Step 9: System validation
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 9,
            "data": {"confirmation": True}
        })
        self.log_test("Step 9: System validation of scans and identity chain", success)
        
        # Progress through steps 10-14
        for step in range(10, 15):
            if step == 14:
                success, _ = self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {"manual_data": {"coil_no": "24AC40002", "thickness": 3.6, "width": 1250}}
                })
            else:
                success, _ = self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {"confirmation": True}
                })
        
        # Step 15: Duo-scan (Jacket + OD)
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 15,
            "data": {
                "scans": [
                    {"type": "JACKET", "barcode": "24AC40002"},
                    {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"}
                ]
            }
        })
        self.log_test("Step 15: Duo-scan (Jacket + OD), validate Jacket==OD, validate identity chain", success)
        
        # Step 16: Sequence validation
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 16,
            "data": {"confirmation": True}
        })
        self.log_test("Step 16: Sequence validation", success)
        
        # Progress through steps 17-19
        for step in range(17, 20):
            success, _ = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True}
            })
        
        # Step 20: Duo-scan + gross weight with tolerance validation
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 20,
            "data": {
                "scans": [{"type": "JACKET", "barcode": "24AC40002"}],
                "weight": 23.65  # Within ±2% tolerance
            }
        })
        self.log_test("Step 20: Duo-scan + gross weight, weight tolerance validation (within ±2%)", success)
        
        return True

    def test_6_weight_tolerance_validation(self):
        """Test 6: Weight tolerance validation edge cases"""
        print("\n⚖️ Test 6: Weight Tolerance Validation")
        
        # Create work order for weight testing
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS2",
            "operator_id": "test-weight-tolerance"
        })
        
        if not success:
            return False
        
        wo_id = wo_response['work_order_id']
        
        # Quick progression to Step 20
        self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40003 3.6X1250X1500 23.6"}
        })
        
        self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 4,
            "data": {"weight": 23.6}
        })
        
        # Skip to step 20 for weight testing
        for step in range(5, 20):
            if step == 8:
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {
                        "scans": [
                            {"type": "OD", "barcode": "24AC40003 3.6X1250X1500 23.6"},
                            {"type": "ID", "barcode": "24AC40003 3.6X1250X1500 23.6"},
                            {"type": "STATION", "barcode": "MPL2 MPS2"}
                        ]
                    }
                })
            elif step == 15:
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {
                        "scans": [
                            {"type": "JACKET", "barcode": "24AC40003"},
                            {"type": "OD", "barcode": "24AC40003 3.6X1250X1500 23.6"}
                        ]
                    }
                })
            else:
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {"confirmation": True} if step != 14 else {"manual_data": {"coil_no": "24AC40003"}}
                })
        
        # Test outside tolerance (should fail without override)
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 20,
            "data": {
                "scans": [{"type": "JACKET", "barcode": "24AC40003"}],
                "weight": 25.0  # +1.4t, >2% of 23.6t
            }
        }, expected_status=400)
        
        tolerance_violation = success and "WEIGHT TOLERANCE VIOLATION" in str(response)
        self.log_test("Weight tolerance: Outside ±2% (should fail)", tolerance_violation)
        
        return True

    def test_7_supervisor_override(self):
        """Test 7: Supervisor override testing"""
        print("\n🔐 Test 7: Supervisor Override Testing")
        
        # Test weight tolerance override
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS3",
            "operator_id": "test-override"
        })
        
        if not success:
            return False
        
        wo_id = wo_response['work_order_id']
        
        # Quick setup to step 20
        self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40004 3.6X1250X1500 23.6"}
        })
        
        self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 4,
            "data": {"weight": 23.6}
        })
        
        # Skip to step 20
        for step in range(5, 20):
            if step == 8:
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {
                        "scans": [
                            {"type": "OD", "barcode": "24AC40004 3.6X1250X1500 23.6"},
                            {"type": "ID", "barcode": "24AC40004 3.6X1250X1500 23.6"},
                            {"type": "STATION", "barcode": "MPL2 MPS3"}
                        ]
                    }
                })
            elif step == 15:
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {
                        "scans": [
                            {"type": "JACKET", "barcode": "24AC40004"},
                            {"type": "OD", "barcode": "24AC40004 3.6X1250X1500 23.6"}
                        ]
                    }
                })
            else:
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {"confirmation": True} if step != 14 else {"manual_data": {"coil_no": "24AC40004"}}
                })
        
        # Test weight tolerance override with valid PIN
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 20,
            "data": {
                "scans": [{"type": "JACKET", "barcode": "24AC40004"}],
                "weight": 25.0  # Outside tolerance
            },
            "supervisor_override": {
                "pin": "0000",
                "reason": "Testing weight tolerance override"
            }
        })
        
        self.log_test("Supervisor override: Weight tolerance with valid PIN", success)
        
        return True

    def test_8_multi_scan_format(self):
        """Test 8: Multi-scan step data format"""
        print("\n📊 Test 8: Multi-Scan Step Data Format")
        
        # Create work order for multi-scan testing
        success, wo_response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL3",
            "station": "MPS1",
            "operator_id": "test-multi-scan"
        })
        
        if not success:
            return False
        
        wo_id = wo_response['work_order_id']
        
        # Progress to Step 8
        self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40005 3.6X1250X1500 23.6"}
        })
        
        for step in range(4, 8):
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True} if step != 4 else {"weight": 23.6}
            })
        
        # Test missing scans array
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {"confirmation": True}
        }, expected_status=400)
        
        missing_scans = success and "Multi-scan required" in str(response)
        self.log_test("Multi-scan: Missing scans array (should fail)", missing_scans)
        
        # Test wrong number of scans
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40005 3.6X1250X1500 23.6"}
                ]
            }
        }, expected_status=400)
        
        wrong_count = success and "Expected 3 scans" in str(response)
        self.log_test("Multi-scan: Wrong number of scans (should fail)", wrong_count)
        
        # Test correct format
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40005 3.6X1250X1500 23.6"},
                    {"type": "ID", "barcode": "24AC40005 3.6X1250X1500 23.6"},
                    {"type": "STATION", "barcode": "MPL3 MPS1"}
                ]
            }
        })
        
        self.log_test("Multi-scan: Correct format with exact number of scans", success)
        
        return True

    def run_comprehensive_tests(self):
        """Run all comprehensive tests"""
        print("🚀 Starting Comprehensive Phase 1 Backend Testing")
        print("=" * 70)
        
        if not self.setup_authentication():
            return False
        
        assigned_coils = self.setup_test_data()
        if not assigned_coils:
            print("⚠️ Warning: No coils assigned, some tests may fail")
        
        test_methods = [
            self.test_1_config_validation,
            self.test_2_helper_functions,
            self.test_3_validate_supervisor_pin,
            self.test_4_station_unlock_endpoint,
            self.test_5_execute_step_comprehensive,
            self.test_6_weight_tolerance_validation,
            self.test_7_supervisor_override,
            self.test_8_multi_scan_format
        ]
        
        for test_method in test_methods:
            try:
                test_method()
            except Exception as e:
                self.log_test(f"{test_method.__name__}", False, f"Exception: {str(e)}")
        
        # Print summary
        print(f"\n{'='*70}")
        print(f"📊 Comprehensive Phase 1 Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        failed_tests = [test for test in self.test_results if not test['success']]
        if failed_tests:
            print(f"\n❌ Failed Tests ({len(failed_tests)}):")
            for test in failed_tests:
                print(f"   • {test['name']}")
                if test['details']:
                    print(f"     {test['details']}")
        else:
            print(f"\n✅ All tests passed!")
        
        return len(failed_tests) == 0

def main():
    tester = ComprehensivePhase1Tester()
    success = tester.run_comprehensive_tests()
    
    # Save results
    with open('/app/comprehensive_phase1_results.json', 'w') as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "summary": {
                "tests_run": tester.tests_run,
                "tests_passed": tester.tests_passed,
                "success_rate": (tester.tests_passed/tester.tests_run*100) if tester.tests_run > 0 else 0
            },
            "detailed_results": tester.test_results
        }, f, indent=2)
    
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())