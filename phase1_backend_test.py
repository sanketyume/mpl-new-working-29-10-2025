#!/usr/bin/env python3
"""
Phase 1 Backend Testing for 27-Step Packing Process
Tests comprehensive validation philosophy including:
- Config validation (BARCODE_UNIQUENESS, WEIGHT_TOLERANCE, SUPERVISOR_PIN)
- Helper functions (check_barcode_uniqueness, validate_weight_tolerance, validate_supervisor_pin, validate_identity_chain)
- Station unlock endpoint
- Comprehensive execute_step testing for key steps
- Supervisor override testing
- Multi-scan step data format validation
"""

import requests
import json
import sys
from datetime import datetime, timedelta
import time

class Phase1BackendTester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        self.work_order_id = None
        self.coil_ids = ["24AC40010", "24AC40002"]  # Existing coils from database

    def log_test(self, name, success, details=""):
        """Log test result"""
        self.tests_run += 1
        if success:
            self.tests_passed += 1
            print(f"✅ {name}")
        else:
            print(f"❌ {name} - {details}")
        
        self.test_results.append({
            "name": name,
            "success": success,
            "details": details,
            "timestamp": datetime.now().isoformat()
        })

    def make_request(self, method, endpoint, data=None, expected_status=200):
        """Make HTTP request with error handling"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}
        
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'

        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=headers, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=headers, timeout=10)

            success = response.status_code == expected_status
            response_data = {}
            
            try:
                response_data = response.json() if response.content else {}
            except:
                pass

            if not success:
                error_detail = response_data.get('detail', f'Status: {response.status_code}')
                return False, error_detail
            
            return True, response_data

        except Exception as e:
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

    def test_config_validation(self):
        """Test Phase 1 configuration values"""
        print("\n📋 Testing Configuration Validation...")
        
        # Import config to verify values
        try:
            import sys
            sys.path.append('/app/backend')
            from config import BARCODE_UNIQUENESS, WEIGHT_TOLERANCE, SUPERVISOR_PIN
            
            # Test BARCODE_UNIQUENESS.retention_days = 2
            retention_days_correct = BARCODE_UNIQUENESS["retention_days"] == 2
            self.log_test("Config: BARCODE_UNIQUENESS.retention_days = 2", 
                         retention_days_correct, 
                         f"Expected 2, got {BARCODE_UNIQUENESS['retention_days']}")
            
            # Test WEIGHT_TOLERANCE with ±2% percentage guard
            percentage_guard_correct = (WEIGHT_TOLERANCE["percentage_guard"]["enabled"] and 
                                      WEIGHT_TOLERANCE["percentage_guard"]["max_delta_percent"] == 2.0)
            self.log_test("Config: WEIGHT_TOLERANCE ±2% percentage guard", 
                         percentage_guard_correct,
                         f"Enabled: {WEIGHT_TOLERANCE['percentage_guard']['enabled']}, Max: {WEIGHT_TOLERANCE['percentage_guard']['max_delta_percent']}%")
            
            # Test SUPERVISOR_PIN configuration
            supervisor_pin_correct = SUPERVISOR_PIN["default_pin"] == "0000"
            self.log_test("Config: SUPERVISOR_PIN = '0000'", 
                         supervisor_pin_correct,
                         f"Expected '0000', got '{SUPERVISOR_PIN['default_pin']}'")
            
            return retention_days_correct and percentage_guard_correct and supervisor_pin_correct
            
        except Exception as e:
            self.log_test("Config validation", False, f"Import error: {str(e)}")
            return False

    def test_helper_functions_via_api(self):
        """Test helper functions through API endpoints"""
        print("\n🔧 Testing Helper Functions via API...")
        
        # Create test work order first
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS1",
            "operator_id": "test-operator-helper"
        })
        
        if not success:
            self.log_test("Helper functions setup", False, "Could not create test work order")
            return False
        
        test_wo_id = response.get('work_order_id')
        
        # Test barcode uniqueness through Step 3 execution
        print("  Testing check_barcode_uniqueness() with 2-day retention...")
        
        # First scan should pass (unique)
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": test_wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40010 3.6X1250X1500 23.6"}
        })
        
        self.log_test("Barcode uniqueness: First scan (unique)", success, 
                     response if not success else "")
        
        # Create another work order to test duplicate
        success2, response2 = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1", 
            "station": "MPS2",
            "operator_id": "test-operator-helper2"
        })
        
        if success2:
            test_wo_id2 = response2.get('work_order_id')
            
            # Second scan with same barcode should fail (duplicate within 2 days)
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": test_wo_id2,
                "step_number": 3,
                "data": {"scan": "24AC40010 3.6X1250X1500 23.6"}
            }, expected_status=400)
            
            duplicate_detected = success and "BARCODE DUPLICATE DETECTED" in str(response)
            self.log_test("Barcode uniqueness: Duplicate detection (2-day retention)", 
                         duplicate_detected, 
                         "Should detect duplicate within 2-day window")
        
        return True

    def test_weight_tolerance_validation(self):
        """Test weight tolerance validation with various combinations"""
        print("\n⚖️ Testing Weight Tolerance Validation...")
        
        # Create work order and progress to Step 20 (weight validation)
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS3", 
            "operator_id": "test-weight-validation"
        })
        
        if not success:
            self.log_test("Weight tolerance setup", False, "Could not create work order")
            return False
        
        wo_id = response.get('work_order_id')
        
        # Progress through steps 3-19 to reach Step 20
        # Step 3: Coil scan
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40002 3.6X1250X1500 23.6"}
        })
        
        if not success:
            self.log_test("Weight tolerance: Step 3 setup", False, "Could not scan coil")
            return False
        
        # Step 4: Net weight
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 4,
            "data": {"weight": 23.6}  # Net weight in tons
        })
        
        if not success:
            self.log_test("Weight tolerance: Step 4 net weight", False, "Could not set net weight")
            return False
        
        # Progress through steps 5-19 (acknowledgment steps)
        for step in range(5, 20):
            if step == 8:
                # Multi-scan step
                success, _ = self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {
                        "scans": [
                            {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                            {"type": "ID", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                            {"type": "STATION", "barcode": "MPL2 MPS3"}
                        ]
                    }
                })
            elif step == 15:
                # Multi-scan step
                success, _ = self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {
                        "scans": [
                            {"type": "JACKET", "barcode": "24AC40002"},
                            {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"}
                        ]
                    }
                })
            else:
                success, _ = self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id,
                    "step_number": step,
                    "data": {"confirmation": True}
                })
            
            if not success:
                self.log_test(f"Weight tolerance: Step {step} progression", False, "Could not progress")
                return False
        
        # Test Step 20: Weight tolerance validation
        
        # Test 1: Within tolerance (should pass)
        net_weight = 23.6  # tons
        gross_within_tolerance = 23.65  # +50kg, well within ±2%
        
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 20,
            "data": {
                "scans": [{"type": "JACKET", "barcode": "24AC40002"}],
                "weight": gross_within_tolerance
            }
        })
        
        self.log_test("Weight tolerance: Within ±2% (should pass)", success,
                     f"Net: {net_weight}t, Gross: {gross_within_tolerance}t")
        
        # Create new work order for out-of-tolerance test
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS4",
            "operator_id": "test-weight-validation2"
        })
        
        if success:
            wo_id2 = response.get('work_order_id')
            
            # Quick progression to Step 20
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 3,
                "data": {"scan": "24AC40002 3.6X1250X1500 23.6"}
            })
            
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 4,
                "data": {"weight": 23.6}
            })
            
            # Skip to step 20 for testing
            for step in range(5, 20):
                if step == 8:
                    self.make_request('POST', 'packing/execute-step', {
                        "work_order_id": wo_id2,
                        "step_number": step,
                        "data": {
                            "scans": [
                                {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                                {"type": "ID", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                                {"type": "STATION", "barcode": "MPL2 MPS4"}
                            ]
                        }
                    })
                elif step == 15:
                    self.make_request('POST', 'packing/execute-step', {
                        "work_order_id": wo_id2,
                        "step_number": step,
                        "data": {
                            "scans": [
                                {"type": "JACKET", "barcode": "24AC40002"},
                                {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"}
                            ]
                        }
                    })
                else:
                    self.make_request('POST', 'packing/execute-step', {
                        "work_order_id": wo_id2,
                        "step_number": step,
                        "data": {"confirmation": True}
                    })
            
            # Test 2: Outside tolerance (should fail without override)
            gross_outside_tolerance = 25.0  # +1.4t, >2% of 23.6t
            
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "24AC40002"}],
                    "weight": gross_outside_tolerance
                }
            }, expected_status=400)
            
            tolerance_violation_detected = success and "WEIGHT TOLERANCE VIOLATION" in str(response)
            self.log_test("Weight tolerance: Outside ±2% (should fail)", 
                         tolerance_violation_detected,
                         f"Net: {net_weight}t, Gross: {gross_outside_tolerance}t")
        
        return True

    def test_supervisor_pin_validation(self):
        """Test supervisor PIN validation"""
        print("\n🔐 Testing Supervisor PIN Validation...")
        
        # Test valid PIN
        success, _ = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1",
            "station": "MPS5",
            "supervisor_pin": "0000",
            "reason": "Test valid PIN"
        })
        
        self.log_test("Supervisor PIN: Valid PIN '0000'", success)
        
        # Test invalid PIN
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL1", 
            "station": "MPS5",
            "supervisor_pin": "1234",
            "reason": "Test invalid PIN"
        }, expected_status=403)
        
        invalid_pin_rejected = success and "Invalid supervisor PIN" in str(response)
        self.log_test("Supervisor PIN: Invalid PIN '1234' (should fail)", 
                     invalid_pin_rejected)
        
        return True

    def test_station_unlock_endpoint(self):
        """Test station unlock endpoint functionality"""
        print("\n🔓 Testing Station Unlock Endpoint...")
        
        # First create a work order to occupy a station
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL3",
            "station": "MPS6",
            "operator_id": "test-unlock-operator"
        })
        
        if not success:
            self.log_test("Station unlock setup", False, "Could not create work order")
            return False
        
        occupied_wo_id = response.get('work_order_id')
        
        # Test unlocking occupied station with valid PIN
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL3",
            "station": "MPS6", 
            "supervisor_pin": "0000",
            "reason": "Testing station unlock with occupied station"
        })
        
        unlock_success = success and "unlocked successfully" in str(response)
        self.log_test("Station unlock: Occupied station with valid PIN", unlock_success)
        
        # Verify work order was aborted
        if unlock_success and occupied_wo_id:
            aborted_wo_mentioned = occupied_wo_id in str(response)
            self.log_test("Station unlock: Work order abortion", aborted_wo_mentioned,
                         f"Should mention aborted work order {occupied_wo_id}")
        
        # Test unlocking non-existent station
        success, response = self.make_request('POST', 'stations/unlock', {
            "mpl": "MPL3",
            "station": "MPS99",
            "supervisor_pin": "0000", 
            "reason": "Test non-existent station"
        }, expected_status=404)
        
        station_not_found = success and "not found" in str(response)
        self.log_test("Station unlock: Non-existent station (should fail)", station_not_found)
        
        return True

    def test_execute_step_key_steps(self):
        """Test comprehensive execute_step functionality for key steps"""
        print("\n🔄 Testing Execute Step for Key Steps...")
        
        # Create work order for comprehensive testing
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS7",
            "operator_id": "test-comprehensive-steps"
        })
        
        if not success:
            self.log_test("Execute step setup", False, "Could not create work order")
            return False
        
        wo_id = response.get('work_order_id')
        
        # Test Step 3: Coil barcode scan with identity binding
        print("  Testing Step 3: Coil identity binding...")
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40010 3.6X1250X1500 23.6"}
        })
        
        step3_success = success
        self.log_test("Step 3: Coil barcode scan with identity binding", success)
        
        if not success:
            return False
        
        # Test Step 4: Net weight capture
        print("  Testing Step 4: Net weight capture...")
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 4,
            "data": {"weight": 23.6, "scale_device": "SCALE_01"}
        })
        
        self.log_test("Step 4: Net weight capture with device/timestamp", success)
        
        if not success:
            return False
        
        # Progress through steps 5-7
        for step in range(5, 8):
            success, _ = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True}
            })
        
        # Test Step 8: Tri-scan (OD + ID + Station)
        print("  Testing Step 8: Tri-scan validation...")
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40010 3.6X1250X1500 23.6"},
                    {"type": "ID", "barcode": "24AC40010 3.6X1250X1500 23.6"},
                    {"type": "STATION", "barcode": "MPL1 MPS7"}
                ]
            }
        })
        
        self.log_test("Step 8: Tri-scan (OD + ID + Station) with identity chain", success)
        
        # Test Step 8 with OD != ID (should fail)
        success2, response2 = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS8", 
            "operator_id": "test-step8-mismatch"
        })
        
        if success2:
            wo_id2 = response2.get('work_order_id')
            
            # Quick setup to step 8
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 3,
                "data": {"scan": "24AC40002 3.6X1250X1500 23.6"}
            })
            
            for step in range(4, 8):
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id2,
                    "step_number": step,
                    "data": {"confirmation": True} if step != 4 else {"weight": 23.6}
                })
            
            # Test OD != ID mismatch
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 8,
                "data": {
                    "scans": [
                        {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"},
                        {"type": "ID", "barcode": "24AC40010 3.6X1250X1500 23.6"},  # Different coil
                        {"type": "STATION", "barcode": "MPL1 MPS8"}
                    ]
                }
            }, expected_status=400)
            
            od_id_mismatch_detected = success and "OD/ID MISMATCH" in str(response)
            self.log_test("Step 8: OD != ID validation (should fail)", od_id_mismatch_detected)
        
        # Continue with original work order - Step 9: System validation
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 9,
            "data": {"confirmation": True}
        })
        
        self.log_test("Step 9: System validation of scans and identity chain", success)
        
        return True

    def test_multi_scan_data_format(self):
        """Test multi-scan step data format validation"""
        print("\n📊 Testing Multi-Scan Data Format...")
        
        # Create work order for multi-scan testing
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL2",
            "station": "MPS9",
            "operator_id": "test-multi-scan"
        })
        
        if not success:
            self.log_test("Multi-scan setup", False, "Could not create work order")
            return False
        
        wo_id = response.get('work_order_id')
        
        # Quick progression to Step 8
        self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40010 3.6X1250X1500 23.6"}
        })
        
        for step in range(4, 8):
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True} if step != 4 else {"weight": 23.6}
            })
        
        # Test Step 8: Missing scans array
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {"confirmation": True}  # Missing "scans" array
        }, expected_status=400)
        
        missing_scans_detected = success and "Multi-scan required" in str(response)
        self.log_test("Multi-scan: Missing scans array (should fail)", missing_scans_detected)
        
        # Test Step 8: Wrong number of scans
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40010 3.6X1250X1500 23.6"}
                    # Missing ID and STATION scans
                ]
            }
        }, expected_status=400)
        
        wrong_scan_count_detected = success and "Expected 3 scans" in str(response)
        self.log_test("Multi-scan: Wrong number of scans (should fail)", wrong_scan_count_detected)
        
        # Test Step 8: Correct format
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40010 3.6X1250X1500 23.6"},
                    {"type": "ID", "barcode": "24AC40010 3.6X1250X1500 23.6"},
                    {"type": "STATION", "barcode": "MPL2 MPS9"}
                ]
            }
        })
        
        self.log_test("Multi-scan: Correct format (should pass)", success)
        
        return True

    def test_supervisor_override_functionality(self):
        """Test supervisor override for various validations"""
        print("\n🔐 Testing Supervisor Override Functionality...")
        
        # Create work order for override testing
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL3",
            "station": "MPS10",
            "operator_id": "test-supervisor-override"
        })
        
        if not success:
            self.log_test("Supervisor override setup", False, "Could not create work order")
            return False
        
        wo_id = response.get('work_order_id')
        
        # Test barcode duplicate override with valid PIN
        # First, create a duplicate scenario by using same barcode as before
        success, response = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40010 3.6X1250X1500 23.6"},  # This should be duplicate
            "supervisor_override": {
                "pin": "0000",
                "reason": "Testing barcode duplicate override"
            }
        })
        
        self.log_test("Supervisor override: Barcode duplicate with valid PIN", success)
        
        # Test override without PIN (should fail)
        success2, response2 = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL3",
            "station": "MPS11",
            "operator_id": "test-no-override"
        })
        
        if success2:
            wo_id2 = response2.get('work_order_id')
            
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 3,
                "data": {"scan": "24AC40010 3.6X1250X1500 23.6"}  # Duplicate without override
            }, expected_status=400)
            
            no_override_blocked = success and "BARCODE DUPLICATE DETECTED" in str(response)
            self.log_test("Supervisor override: No override for duplicate (should fail)", 
                         no_override_blocked)
        
        return True

    def test_identity_chain_validation(self):
        """Test identity chain validation across steps"""
        print("\n🔗 Testing Identity Chain Validation...")
        
        # Create work order for identity chain testing
        success, response = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS12",
            "operator_id": "test-identity-chain"
        })
        
        if not success:
            self.log_test("Identity chain setup", False, "Could not create work order")
            return False
        
        wo_id = response.get('work_order_id')
        
        # Step 3: Establish identity with coil scan
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 3,
            "data": {"scan": "24AC40002 3.6X1250X1500 23.6"}
        })
        
        if not success:
            self.log_test("Identity chain: Step 3 setup", False, "Could not establish identity")
            return False
        
        # Progress to Step 8
        for step in range(4, 8):
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id,
                "step_number": step,
                "data": {"confirmation": True} if step != 4 else {"weight": 23.6}
            })
        
        # Test Step 8: Identity chain validation (matching coil)
        success, _ = self.make_request('POST', 'packing/execute-step', {
            "work_order_id": wo_id,
            "step_number": 8,
            "data": {
                "scans": [
                    {"type": "OD", "barcode": "24AC40002 3.6X1250X1500 23.6"},  # Matches Step 3
                    {"type": "ID", "barcode": "24AC40002 3.6X1250X1500 23.6"},  # Matches Step 3
                    {"type": "STATION", "barcode": "MPL1 MPS12"}
                ]
            }
        })
        
        self.log_test("Identity chain: Step 8 matching coil (should pass)", success)
        
        # Test identity chain break (different coil)
        success2, response2 = self.make_request('POST', 'packing/direct-start', {
            "mpl": "MPL1",
            "station": "MPS13",
            "operator_id": "test-identity-break"
        })
        
        if success2:
            wo_id2 = response2.get('work_order_id')
            
            # Step 3: Different coil
            self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 3,
                "data": {"scan": "24AC40002 3.6X1250X1500 23.6"}
            })
            
            # Progress to Step 8
            for step in range(4, 8):
                self.make_request('POST', 'packing/execute-step', {
                    "work_order_id": wo_id2,
                    "step_number": step,
                    "data": {"confirmation": True} if step != 4 else {"weight": 23.6}
                })
            
            # Step 8: Different coil (should fail)
            success, response = self.make_request('POST', 'packing/execute-step', {
                "work_order_id": wo_id2,
                "step_number": 8,
                "data": {
                    "scans": [
                        {"type": "OD", "barcode": "24AC40010 3.6X1250X1500 23.6"},  # Different from Step 3
                        {"type": "ID", "barcode": "24AC40010 3.6X1250X1500 23.6"},
                        {"type": "STATION", "barcode": "MPL1 MPS13"}
                    ]
                }
            }, expected_status=400)
            
            identity_break_detected = success and "IDENTITY CHAIN BROKEN" in str(response)
            self.log_test("Identity chain: Step 8 different coil (should fail)", 
                         identity_break_detected)
        
        return True

    def run_all_tests(self):
        """Run all Phase 1 backend tests"""
        print("🚀 Starting Phase 1 Backend Testing")
        print("=" * 60)
        
        if not self.authenticate():
            print("❌ Authentication failed - cannot proceed with tests")
            return False
        
        test_methods = [
            self.test_config_validation,
            self.test_helper_functions_via_api,
            self.test_weight_tolerance_validation,
            self.test_supervisor_pin_validation,
            self.test_station_unlock_endpoint,
            self.test_execute_step_key_steps,
            self.test_multi_scan_data_format,
            self.test_supervisor_override_functionality,
            self.test_identity_chain_validation
        ]
        
        for test_method in test_methods:
            try:
                test_method()
            except Exception as e:
                self.log_test(f"{test_method.__name__}", False, f"Exception: {str(e)}")
        
        # Print summary
        print(f"\n{'='*60}")
        print(f"📊 Phase 1 Backend Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        failed_tests = [test for test in self.test_results if not test['success']]
        if failed_tests:
            print(f"\n❌ Failed Tests ({len(failed_tests)}):")
            for test in failed_tests:
                print(f"   • {test['name']}: {test['details']}")
        else:
            print(f"\n✅ All tests passed!")
        
        return len(failed_tests) == 0

def main():
    """Main test execution"""
    tester = Phase1BackendTester()
    success = tester.run_all_tests()
    
    # Save results
    with open('/app/phase1_test_results.json', 'w') as f:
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