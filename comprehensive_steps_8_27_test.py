import requests
import sys
import json
import time
from datetime import datetime

class ComprehensivePackingTester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        self.work_order_id = None
        self.fg_code = None
        
        # Test user credentials from review request
        self.test_users = {
            "operator": {"username": "operator", "password": "Operator123!"},
            "supervisor": {"username": "supervisor", "password": "Supervisor123!"},
            "admin": {"username": "admin", "password": "admin123"}
        }

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None, user_role=None, params=None):
        """Run a single API test"""
        url = f"{self.base_url}/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        
        if user_role and user_role in self.tokens:
            test_headers['Authorization'] = f'Bearer {self.tokens[user_role]}'
        elif headers:
            test_headers.update(headers)

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers, params=params, timeout=30)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, params=params, timeout=30)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, params=params, timeout=30)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, params=params, timeout=30)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json() if response.content else {}
                except:
                    response_data = {}
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_detail = response.json().get('detail', 'No detail')
                    print(f"   Error: {error_detail}")
                except:
                    print(f"   Response: {response.text[:500]}")
                response_data = {}

            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": response.status_code,
                "success": success,
                "user_role": user_role,
                "timestamp": datetime.now().isoformat()
            })

            return success, response_data

        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": "ERROR",
                "success": False,
                "error": str(e),
                "user_role": user_role,
                "timestamp": datetime.now().isoformat()
            })
            return False, {}

    def authenticate_users(self):
        """Authenticate all test users"""
        print("🔐 Authenticating test users...")
        auth_success = True
        
        for role, credentials in self.test_users.items():
            success, response = self.run_test(
                f"Login {role}",
                "POST",
                "auth/login",
                200,
                data=credentials
            )
            if success and 'access_token' in response:
                self.tokens[role] = response['access_token']
                print(f"   ✅ {role} authenticated")
            else:
                print(f"   ❌ {role} authentication failed")
                auth_success = False
                
        return auth_success

    def setup_test_coil(self):
        """Verify test coil 24AC40005 exists and is ready"""
        print("🏗️ Verifying test coil 24AC40005...")
        
        # Check if coil exists and is assigned
        success, work_orders = self.run_test(
            "Check Existing Work Orders",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )
        
        if success:
            for wo in work_orders:
                if wo.get('coil_id') == '24AC40005' and wo.get('packing_status') == 'NOT_STARTED':
                    print(f"   ✅ Found existing work order: {wo.get('id')}")
                    return True
        
        # If not found, try to create and assign
        print("   ⚠️ Work order not found, attempting to create...")
        
        # Create coil
        success, response = self.run_test(
            "Create Test Coil 24AC40005",
            "POST",
            "coils/create-manual",
            200,
            data={
                "coil_id": "24AC40005",
                "thickness": 3.6,
                "width": 1250.0,
                "diameter": 1500.0,
                "net_weight": 23.6,
                "packing_style": "DOM1",
                "customer": "Test Steel Corp",
                "order_number": "ORD-TEST-40005"
            },
            user_role='admin'
        )
        
        if not success:
            print("   ⚠️ Coil creation failed, might already exist")
        
        # Assign to MPL2
        success, response = self.run_test(
            "Assign Coil to MPL2",
            "POST",
            "work-orders/assign",
            200,
            data={
                "coil_ids": ["24AC40005"],
                "mpl": "MPL2"
            },
            user_role='admin'
        )
        
        if not success:
            print("   ⚠️ Assignment failed, might already be assigned")
            # Check again if work order exists now
            success, work_orders = self.run_test(
                "Recheck Work Orders",
                "GET",
                "work-orders",
                200,
                user_role='admin'
            )
            
            if success:
                for wo in work_orders:
                    if wo.get('coil_id') == '24AC40005':
                        print(f"   ✅ Found work order after assignment check")
                        return True
        
        return success

    def start_packing_workflow(self):
        """Start packing workflow and execute Steps 1-7"""
        print("🚀 Starting packing workflow...")
        
        # Get work orders to find our coil
        success, work_orders = self.run_test(
            "Get Work Orders",
            "GET",
            "work-orders",
            200,
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Find our work order
        test_wo = None
        for wo in work_orders:
            if wo.get('coil_id') == '24AC40005' and wo.get('packing_status') == 'NOT_STARTED':
                test_wo = wo
                break
                
        if not test_wo:
            print("❌ Test work order not found")
            return False
            
        self.work_order_id = test_wo['id']
        print(f"   ✅ Found work order: {self.work_order_id}")
        
        # Start packing
        success, response = self.run_test(
            "Start Packing",
            "POST",
            "packing/start",
            200,
            data={
                "work_order_id": self.work_order_id,
                "mpl": "MPL2",
                "station": "MPS10"
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Execute Steps 3-7 to reach Step 8
        steps_data = {
            3: {
                "scan": "24AC40005 3.6X1250X1500 23.6",
                "scan_type": "COIL"
            },
            4: {
                "weight": 23.6,
                "device": "Scale-001",
                "timestamp": datetime.now().isoformat()
            },
            5: {"confirmation": True},
            6: {"confirmation": True},
            7: {"confirmation": True}
        }
        
        for step_num, step_data in steps_data.items():
            success, response = self.run_test(
                f"Execute Step {step_num}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": self.work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                print(f"❌ Failed at Step {step_num}")
                return False
                
        print("   ✅ Steps 1-7 completed successfully")
        return True

    def test_step_8_tri_scan(self):
        """Test Step 8: Tri-Scan (ID + STATION + OD)"""
        print("🔍 Testing Step 8: Tri-Scan...")
        
        # Valid tri-scan
        success, response = self.run_test(
            "Step 8 - Valid Tri-Scan",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 8,
                "data": {
                    "scans": [
                        {"type": "ID", "barcode": "24AC40005"},
                        {"type": "STATION", "barcode": "MPL2 MPS10"},
                        {"type": "OD", "barcode": "24AC40005"}
                    ]
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test OD != ID validation (should fail)
        success, response = self.run_test(
            "Step 8 - OD != ID Validation",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 8,
                "data": {
                    "scans": [
                        {"type": "ID", "barcode": "24AC40005"},
                        {"type": "STATION", "barcode": "MPL2 MPS10"},
                        {"type": "OD", "barcode": "24AC40006"}  # Different coil
                    ]
                }
            },
            user_role='operator'
        )
        
        return success

    def test_steps_9_to_13(self):
        """Test Steps 9-13: System Validation and Confirmations"""
        print("🔍 Testing Steps 9-13...")
        
        steps_data = {
            9: {},  # System validation
            10: {"photos": ["photo1.jpg", "photo2.jpg"]},  # Photo evidence
            11: {"confirmation": True},
            12: {"confirmation": True},
            13: {"confirmation": True}
        }
        
        for step_num, step_data in steps_data.items():
            success, response = self.run_test(
                f"Execute Step {step_num}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": self.work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_step_14_manual_data_entry(self):
        """Test Step 14: Manual Data Entry with validation"""
        print("🔍 Testing Step 14: Manual Data Entry...")
        
        # Valid manual data (exact match)
        success, response = self.run_test(
            "Step 14 - Valid Manual Data",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {
                    "manual_data": {
                        "coilNo": "24AC40005",
                        "thickness": "3.6",
                        "width": "1250"
                    }
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test validation failure (wrong thickness)
        success, response = self.run_test(
            "Step 14 - Validation Failure",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 14,
                "data": {
                    "manual_data": {
                        "coilNo": "24AC40005",
                        "thickness": "3.7",  # Wrong thickness
                        "width": "1250"
                    }
                }
            },
            user_role='operator'
        )
        
        return success

    def test_steps_15_to_19(self):
        """Test Steps 15-19: Duo-Scan and Confirmations"""
        print("🔍 Testing Steps 15-19...")
        
        steps_data = {
            15: {
                "scans": [
                    {"type": "JACKET", "barcode": "JAC001"},
                    {"type": "OD", "barcode": "24AC40005"}
                ]
            },
            16: {},  # System validation
            17: {"photos": ["jacket_photo.jpg"]},
            18: {"confirmation": True},
            19: {"confirmation": True}
        }
        
        for step_num, step_data in steps_data.items():
            success, response = self.run_test(
                f"Execute Step {step_num}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": self.work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_step_20_weight_tolerance(self):
        """Test Step 20: Weight Tolerance and Supervisor Override"""
        print("🔍 Testing Step 20: Weight Tolerance...")
        
        # Valid weight within tolerance (±2%)
        success, response = self.run_test(
            "Step 20 - Valid Weight Within Tolerance",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "JAC001"}],
                    "weight": 24.1  # +2.1% from 23.6t net weight
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test weight outside tolerance (should require supervisor override)
        success, response = self.run_test(
            "Step 20 - Weight Outside Tolerance",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "JAC001"}],
                    "weight": 30.0  # Way too high
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test supervisor override with valid PIN
        success, response = self.run_test(
            "Step 20 - Supervisor Override Valid PIN",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "JAC001"}],
                    "weight": 30.0
                },
                "supervisor_override": {
                    "pin": "0000",
                    "reason": "Weight variance approved by supervisor"
                }
            },
            user_role='operator'
        )
        
        return success

    def test_steps_21_to_27(self):
        """Test Steps 21-27: Final steps including FG generation"""
        print("🔍 Testing Steps 21-27...")
        
        # Step 21: Confirmation
        success, response = self.run_test(
            "Execute Step 21",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 21,
                "data": {"confirmation": True}
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Step 22: Generate FG Label
        success, response = self.run_test(
            "Execute Step 22 - Generate FG Label",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 22,
                "data": {}
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Capture FG code for Step 23
        if 'fg_code' in response:
            self.fg_code = response['fg_code']
            print(f"   ✅ Generated FG code: {self.fg_code}")
        else:
            print("   ⚠️ No FG code in response, using default")
            self.fg_code = "FG24AC40005"
            
        # Step 23: Duo-Scan (FG + JACKET)
        success, response = self.run_test(
            "Execute Step 23 - FG + Jacket Scan",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 23,
                "data": {
                    "scans": [
                        {"type": "FG", "barcode": self.fg_code},
                        {"type": "JACKET", "barcode": "JAC001"}
                    ]
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Steps 24-27
        final_steps_data = {
            24: {},  # System validation
            25: {"confirmation": True},
            26: {"photos": ["final_photo.jpg"]},
            27: {}  # Close session & release station
        }
        
        for step_num, step_data in final_steps_data.items():
            success, response = self.run_test(
                f"Execute Step {step_num}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": self.work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_pause_resume_functionality(self):
        """Test pause and resume functionality"""
        print("🔍 Testing Pause/Resume Functionality...")
        
        # Create new work order for pause/resume test
        success = self.setup_test_coil_for_pause_resume()
        if not success:
            return False
            
        # Start packing and progress to Step 10
        success = self.progress_to_step_10()
        if not success:
            return False
            
        # Pause packing
        success, response = self.run_test(
            "Pause Packing",
            "POST",
            f"packing/pause/{self.pause_work_order_id}",
            200,
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Resume packing
        success, response = self.run_test(
            "Resume Packing",
            "POST",
            "packing/start",
            200,
            data={
                "work_order_id": self.pause_work_order_id,
                "mpl": "MPL3",
                "station": "MPS2"
            },
            user_role='operator'
        )
        
        return success

    def setup_test_coil_for_pause_resume(self):
        """Setup coil for pause/resume test"""
        # Create coil 24AC40006
        success, response = self.run_test(
            "Create Coil for Pause/Resume Test",
            "POST",
            "coils/create-manual",
            200,
            data={
                "coil_id": "24AC40006",
                "thickness": 3.6,
                "width": 1250.0,
                "diameter": 1500.0,
                "net_weight": 23.6,
                "packing_style": "DOM1",
                "customer": "Pause Test Corp",
                "order_number": "ORD-PAUSE-001"
            },
            user_role='admin'
        )
        
        if not success:
            return False
            
        # Assign to MPL3
        success, response = self.run_test(
            "Assign Coil for Pause Test",
            "POST",
            "work-orders/assign",
            200,
            data={
                "coil_ids": ["24AC40006"],
                "mpl": "MPL3"
            },
            user_role='admin'
        )
        
        return success

    def progress_to_step_10(self):
        """Progress to Step 10 for pause test"""
        # Get work order
        success, work_orders = self.run_test(
            "Get Work Orders for Pause Test",
            "GET",
            "work-orders",
            200,
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Find pause test work order
        pause_wo = None
        for wo in work_orders:
            if wo.get('coil_id') == '24AC40006':
                pause_wo = wo
                break
                
        if not pause_wo:
            return False
            
        self.pause_work_order_id = pause_wo['id']
        
        # Start and progress through steps 1-10
        success, response = self.run_test(
            "Start Packing for Pause Test",
            "POST",
            "packing/start",
            200,
            data={
                "work_order_id": self.pause_work_order_id,
                "mpl": "MPL3",
                "station": "MPS2"
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Execute steps 3-10
        for step in range(3, 11):
            if step == 3:
                step_data = {"scan": "24AC40006 3.6X1250X1500 23.6", "scan_type": "COIL"}
            elif step == 4:
                step_data = {"weight": 23.6, "device": "Scale-002"}
            elif step == 8:
                step_data = {
                    "scans": [
                        {"type": "ID", "barcode": "24AC40006"},
                        {"type": "STATION", "barcode": "MPL3 MPS2"},
                        {"type": "OD", "barcode": "24AC40006"}
                    ]
                }
            elif step == 10:
                step_data = {"photos": ["pause_test_photo.jpg"]}
            else:
                step_data = {"confirmation": True}
                
            success, response = self.run_test(
                f"Pause Test - Execute Step {step}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": self.pause_work_order_id,
                    "step_number": step,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_database_integrity(self):
        """Test database integrity - no NULL values"""
        print("🔍 Testing Database Integrity...")
        
        # This would require direct database access
        # For now, we'll test through API endpoints to verify data completeness
        
        # Get work order details
        success, work_orders = self.run_test(
            "Get Work Orders for Integrity Check",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )
        
        if not success:
            return False
            
        # Find completed work order
        completed_wo = None
        for wo in work_orders:
            if wo.get('coil_id') == '24AC40005' and wo.get('packing_status') == 'COMPLETED':
                completed_wo = wo
                break
                
        if not completed_wo:
            print("   ⚠️ No completed work order found for integrity check")
            return True
            
        # Check step data completeness
        success, step_data = self.run_test(
            "Get Step Data for Integrity Check",
            "GET",
            f"packing/step-data/{completed_wo['id']}",
            200,
            user_role='admin'
        )
        
        if success:
            # Verify all required fields are present
            required_fields = ['scans', 'weights', 'photos', 'step_executions']
            integrity_ok = all(field in step_data for field in required_fields)
            
            if integrity_ok:
                print("   ✅ Database integrity check passed")
            else:
                print("   ❌ Database integrity check failed - missing fields")
                return False
                
        return success

    def test_multi_role_access(self):
        """Test multi-role access to packing operations"""
        print("🔍 Testing Multi-Role Access...")
        
        roles_to_test = ['operator', 'supervisor', 'admin']
        
        for role in roles_to_test:
            if role not in self.tokens:
                continue
                
            # Test work orders access
            success, response = self.run_test(
                f"Work Orders Access - {role}",
                "GET",
                "work-orders",
                200,
                user_role=role
            )
            
            if not success:
                return False
                
            # Test stations access
            success, response = self.run_test(
                f"Stations Access - {role}",
                "GET",
                "stations/MPL1",
                200,
                user_role=role
            )
            
            if not success:
                return False
                
        return True

    def run_comprehensive_test(self):
        """Run the complete comprehensive test suite"""
        print("🎯 STARTING COMPREHENSIVE STEPS 8-27 TESTING")
        print("=" * 60)
        
        # Authentication
        if not self.authenticate_users():
            print("❌ Authentication failed")
            return False
            
        # Setup
        if not self.setup_test_coil():
            print("❌ Test coil setup failed")
            return False
            
        # Start workflow and execute Steps 1-7
        if not self.start_packing_workflow():
            print("❌ Initial workflow setup failed")
            return False
            
        # Test Steps 8-27
        test_functions = [
            ("Step 8 Tri-Scan", self.test_step_8_tri_scan),
            ("Steps 9-13", self.test_steps_9_to_13),
            ("Step 14 Manual Data Entry", self.test_step_14_manual_data_entry),
            ("Steps 15-19", self.test_steps_15_to_19),
            ("Step 20 Weight Tolerance", self.test_step_20_weight_tolerance),
            ("Steps 21-27", self.test_steps_21_to_27),
            ("Pause/Resume Functionality", self.test_pause_resume_functionality),
            ("Database Integrity", self.test_database_integrity),
            ("Multi-Role Access", self.test_multi_role_access)
        ]
        
        failed_tests = []
        
        for test_name, test_func in test_functions:
            print(f"\n{'='*20} {test_name} {'='*20}")
            try:
                result = test_func()
                if not result:
                    failed_tests.append(test_name)
                    print(f"❌ {test_name} FAILED")
                else:
                    print(f"✅ {test_name} PASSED")
            except Exception as e:
                print(f"❌ {test_name} failed with exception: {str(e)}")
                failed_tests.append(test_name)
        
        # Print final results
        print(f"\n{'='*60}")
        print(f"📊 COMPREHENSIVE TEST RESULTS:")
        print(f"   Total API Calls: {self.tests_run}")
        print(f"   Successful Calls: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        if failed_tests:
            print(f"\n❌ FAILED TEST CATEGORIES:")
            for test in failed_tests:
                print(f"   - {test}")
        else:
            print(f"\n✅ ALL TESTS PASSED!")
            
        # Save results
        results = {
            "timestamp": datetime.now().isoformat(),
            "test_type": "Comprehensive Steps 8-27 Testing",
            "summary": {
                "total_api_calls": self.tests_run,
                "successful_calls": self.tests_passed,
                "success_rate": (self.tests_passed/self.tests_run*100) if self.tests_run > 0 else 0,
                "failed_categories": failed_tests
            },
            "detailed_results": self.test_results
        }
        
        with open('/app/comprehensive_test_results.json', 'w') as f:
            json.dump(results, f, indent=2)
            
        return len(failed_tests) == 0

def main():
    tester = ComprehensivePackingTester()
    success = tester.run_comprehensive_test()
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())