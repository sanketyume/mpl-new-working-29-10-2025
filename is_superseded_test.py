import requests
import sys
import json
from datetime import datetime
import time

class IsSupersededTester:
    def __init__(self, base_url="https://coilpack-flow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        self.work_order_id = None
        self.coil_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None, user_role=None):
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
                response = requests.get(url, headers=test_headers, timeout=15)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, timeout=15)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, timeout=15)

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
                    print(f"   Response: {response.text[:300]}")
                response_data = {}

            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": response.status_code,
                "success": success,
                "user_role": user_role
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
                "user_role": user_role
            })
            return False, {}

    def authenticate(self):
        """Authenticate as operator"""
        print("🔐 Authenticating...")
        success, response = self.run_test(
            "Login as Operator",
            "POST",
            "auth/login",
            200,
            data={"username": "operator", "password": "operator123"}
        )
        if success and 'access_token' in response:
            self.tokens['operator'] = response['access_token']
            print(f"   ✅ Token stored for operator")
            return True
        return False

    def setup_test_coil(self):
        """Create a test coil for our tests"""
        print("\n📦 Setting up test coil...")
        
        # First authenticate as admin to create coil
        admin_success, admin_response = self.run_test(
            "Login as Admin",
            "POST",
            "auth/login",
            200,
            data={"username": "admin", "password": "admin123"}
        )
        
        if admin_success and 'access_token' in admin_response:
            self.tokens['admin'] = admin_response['access_token']
            
            # Create a unique test coil
            test_coil_id = f"TEST{int(time.time())}"
            self.coil_id = test_coil_id
            
            coil_success, coil_response = self.run_test(
                "Create Test Coil",
                "POST",
                "coils/create-manual",
                200,
                data={
                    "coil_id": test_coil_id,
                    "thickness": 3.6,
                    "width": 1250,
                    "diameter": 1500,
                    "net_weight": 23.6,
                    "packing_style": "DOM1",
                    "customer": "Test Customer",
                    "order_number": "TEST-ORDER-001"
                },
                user_role='admin'
            )
            
            if coil_success:
                print(f"   ✅ Created test coil: {test_coil_id}")
                return True
        
        return False

    def start_work_order(self):
        """Start a work order for testing"""
        print("\n🚀 Starting work order...")
        
        # Create direct start work order - use an available station
        success, response = self.run_test(
            "Direct Start Packing",
            "POST",
            "packing/direct-start",
            200,
            data={
                "mpl": "MPL1",
                "station": "MPS3",  # Use available station
                "operator_id": "test-operator-superseded"
            },
            user_role='operator'
        )
        
        if success and 'work_order_id' in response:
            self.work_order_id = response['work_order_id']
            print(f"   ✅ Created work order: {self.work_order_id}")
            return True
        
        return False

    def execute_step_3_first_time(self):
        """Execute Step 3 (scan coil barcode) - First time"""
        print("\n📋 Executing Step 3 - First Time...")
        
        barcode = f"{self.coil_id} 3.6X1250X1500 23.6"
        
        success, response = self.run_test(
            "Step 3 - First Execution (Coil Scan)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 3,
                "data": {
                    "scan": barcode,
                    "scan_type": "COIL"
                }
            },
            user_role='operator'
        )
        
        if success:
            print(f"   ✅ Step 3 executed successfully with coil: {self.coil_id}")
            return True
        
        return False

    def execute_step_4(self):
        """Execute Step 4 (net weight)"""
        print("\n⚖️ Executing Step 4 - Net Weight...")
        
        success, response = self.run_test(
            "Step 4 - Net Weight",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 4,
                "data": {
                    "weight": 23.6,
                    "device": "Scale-001",
                    "timestamp": datetime.now().isoformat()
                }
            },
            user_role='operator'
        )
        
        if success:
            print(f"   ✅ Step 4 executed successfully")
            return True
        
        return False

    def go_back_to_step_3(self):
        """Go back to Step 3 using the go-back endpoint"""
        print("\n⬅️ Going back to Step 3...")
        
        success, response = self.run_test(
            "Go Back to Step 3",
            "POST",
            f"packing/go-back/{self.work_order_id}",
            200,
            data={"target_step": 3},
            user_role='operator'
        )
        
        if success:
            print(f"   ✅ Successfully went back to Step 3")
            return True
        
        return False

    def execute_step_3_second_time(self):
        """Execute Step 3 (scan coil barcode) - Second time"""
        print("\n📋 Executing Step 3 - Second Time (Re-execution)...")
        
        barcode = f"{self.coil_id} 3.6X1250X1500 23.6"
        
        success, response = self.run_test(
            "Step 3 - Second Execution (Re-scan Same Coil)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 3,
                "data": {
                    "scan": barcode,
                    "scan_type": "COIL"
                }
            },
            user_role='operator'
        )
        
        if success:
            print(f"   ✅ Step 3 re-executed successfully")
            return True
        
        return False

    def check_database_records(self):
        """Check database records to verify is_superseded flag implementation"""
        print("\n🔍 Checking Database Records...")
        
        # We'll use the step-data endpoint to check what records are returned
        # This endpoint should filter out superseded records
        success, response = self.run_test(
            "Get Step Data (Should Filter Superseded)",
            "GET",
            f"packing/step-data/{self.work_order_id}/3",
            200,
            user_role='operator'
        )
        
        if success and response:
            step_data = response.get('step_data', {})
            scans = step_data.get('scans', [])
            
            print(f"   📊 Step 3 data returned: {len(scans)} scan records")
            
            # Should only return 1 scan (the latest, non-superseded one)
            if len(scans) == 1:
                print(f"   ✅ Correct: Only 1 scan record returned (duplicates filtered)")
                scan = scans[0]
                print(f"   📋 Scan details: {scan.get('barcode', 'N/A')[:50]}...")
                return True
            else:
                print(f"   ❌ Expected 1 scan record, got {len(scans)}")
                for i, scan in enumerate(scans):
                    print(f"      Scan {i+1}: {scan.get('barcode', 'N/A')[:50]}...")
                return False
        
        return False

    def test_report_endpoints(self):
        """Test that report endpoints filter superseded records"""
        print("\n📊 Testing Report Endpoints...")
        
        # Test internal report endpoint
        internal_success, internal_response = self.run_test(
            "Internal Coil Packing Report",
            "GET",
            f"reports/coil-packing/{self.coil_id}",
            200,
            user_role='operator'
        )
        
        internal_valid = False
        if internal_success and internal_response:
            steps = internal_response.get('steps', [])
            step_3_entries = [step for step in steps if step.get('step_number') == 3]
            
            print(f"   📋 Internal report - Step 3 entries: {len(step_3_entries)}")
            
            if len(step_3_entries) == 1:
                print(f"   ✅ Internal report: Only 1 Step 3 entry (no duplicates)")
                internal_valid = True
            else:
                print(f"   ❌ Internal report: Expected 1 Step 3 entry, got {len(step_3_entries)}")
        
        # Test customer report endpoint (if coil is completed)
        customer_success, customer_response = self.run_test(
            "Customer Packing Report",
            "GET",
            f"reports/coil-packing-customer/{self.coil_id}",
            404,  # Expect 404 since coil is not completed
            user_role='operator'
        )
        
        # 404 is expected for in-progress coil, so this is success
        customer_valid = customer_success
        if customer_valid:
            print(f"   ✅ Customer report: Correctly returned 404 for in-progress coil")
        
        return internal_valid and customer_valid

    def test_photo_superseding(self):
        """Test photo superseding functionality"""
        print("\n📸 Testing Photo Superseding...")
        
        # First, progress to Step 10 (photo step)
        print("   📋 Progressing to Step 10...")
        
        # Execute steps 5-9 to reach step 10
        for step in range(5, 10):
            step_success, _ = self.run_test(
                f"Progress to Step {step + 1}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": self.work_order_id,
                    "step_number": step,
                    "data": {"confirmation": True}
                },
                user_role='operator'
            )
            if not step_success:
                print(f"   ❌ Failed to progress to step {step + 1}")
                return False
        
        # Upload 2 photos at Step 10 (first time)
        print("   📸 Uploading photos - First time...")
        photo_success_1, _ = self.run_test(
            "Step 10 - Upload Photos (First Time)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 10,
                "data": {
                    "photos": [
                        {"filename": "bare_stage_1.jpg", "file_hash": "hash1"},
                        {"filename": "bare_stage_2.jpg", "file_hash": "hash2"}
                    ]
                }
            },
            user_role='operator'
        )
        
        if not photo_success_1:
            print("   ❌ Failed to upload photos first time")
            return False
        
        # Progress to Step 11
        step11_success, _ = self.run_test(
            "Progress to Step 11",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 11,
                "data": {"confirmation": True}
            },
            user_role='operator'
        )
        
        if not step11_success:
            print("   ❌ Failed to progress to step 11")
            return False
        
        # Go back to Step 10
        print("   ⬅️ Going back to Step 10...")
        back_success, _ = self.run_test(
            "Go Back to Step 10",
            "POST",
            f"packing/go-back/{self.work_order_id}",
            200,
            data={"target_step": 10},
            user_role='operator'
        )
        
        if not back_success:
            print("   ❌ Failed to go back to step 10")
            return False
        
        # Upload 2 more photos at Step 10 (second time)
        print("   📸 Uploading photos - Second time...")
        photo_success_2, _ = self.run_test(
            "Step 10 - Upload Photos (Second Time)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": self.work_order_id,
                "step_number": 10,
                "data": {
                    "photos": [
                        {"filename": "bare_stage_3.jpg", "file_hash": "hash3"},
                        {"filename": "bare_stage_4.jpg", "file_hash": "hash4"}
                    ]
                }
            },
            user_role='operator'
        )
        
        if not photo_success_2:
            print("   ❌ Failed to upload photos second time")
            return False
        
        # Check step data to verify only latest photos are returned
        print("   🔍 Checking photo records...")
        step_data_success, step_data_response = self.run_test(
            "Get Step 10 Data (Check Photos)",
            "GET",
            f"packing/step-data/{self.work_order_id}/10",
            200,
            user_role='operator'
        )
        
        if step_data_success and step_data_response:
            step_data = step_data_response.get('step_data', {})
            photos = step_data.get('photos', [])
            
            print(f"   📊 Step 10 photos returned: {len(photos)}")
            
            if len(photos) == 2:
                print(f"   ✅ Correct: Only 2 photo records returned (old photos superseded)")
                # Check if these are the latest photos
                filenames = [photo.get('filename', '') for photo in photos]
                if 'bare_stage_3.jpg' in filenames and 'bare_stage_4.jpg' in filenames:
                    print(f"   ✅ Correct: Latest photos are returned")
                    return True
                else:
                    print(f"   ❌ Wrong photos returned: {filenames}")
                    return False
            else:
                print(f"   ❌ Expected 2 photo records, got {len(photos)}")
                return False
        
        return False

    def test_step_execution_superseding(self):
        """Test that step executions are also superseded"""
        print("\n🔄 Testing Step Execution Superseding...")
        
        # Get all step data for the work order
        success, response = self.run_test(
            "Get All Step Data",
            "GET",
            f"packing/step-data/{self.work_order_id}",
            200,
            user_role='operator'
        )
        
        if success and response:
            step_data = response.get('step_data', {})
            
            # Check Step 3 executions
            step_3_executions = step_data.get('step_executions', {}).get('3', [])
            print(f"   📊 Step 3 executions returned: {len(step_3_executions)}")
            
            if len(step_3_executions) == 1:
                print(f"   ✅ Correct: Only 1 step execution returned for Step 3")
                return True
            else:
                print(f"   ❌ Expected 1 step execution, got {len(step_3_executions)}")
                return False
        
        return False

    def run_comprehensive_test(self):
        """Run the comprehensive is_superseded flag test"""
        print("🚀 Starting Comprehensive is_superseded Flag Test")
        print("=" * 60)
        
        # Test sequence
        test_steps = [
            ("Authentication", self.authenticate),
            ("Setup Test Coil", self.setup_test_coil),
            ("Start Work Order", self.start_work_order),
            ("Execute Step 3 - First Time", self.execute_step_3_first_time),
            ("Execute Step 4", self.execute_step_4),
            ("Go Back to Step 3", self.go_back_to_step_3),
            ("Execute Step 3 - Second Time", self.execute_step_3_second_time),
            ("Check Database Records", self.check_database_records),
            ("Test Report Endpoints", self.test_report_endpoints),
            ("Test Photo Superseding", self.test_photo_superseding),
            ("Test Step Execution Superseding", self.test_step_execution_superseding),
        ]
        
        failed_steps = []
        
        for step_name, step_func in test_steps:
            print(f"\n{'='*20} {step_name} {'='*20}")
            try:
                result = step_func()
                if not result:
                    failed_steps.append(step_name)
                    print(f"❌ {step_name} FAILED")
                else:
                    print(f"✅ {step_name} PASSED")
            except Exception as e:
                print(f"❌ {step_name} failed with exception: {str(e)}")
                failed_steps.append(step_name)
        
        # Print final results
        print(f"\n{'='*60}")
        print(f"📊 is_superseded Flag Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        if failed_steps:
            print(f"\n❌ Failed Steps: {', '.join(failed_steps)}")
            return False
        else:
            print(f"\n✅ All steps passed! is_superseded flag implementation working correctly!")
            return True

def main():
    tester = IsSupersededTester()
    success = tester.run_comprehensive_test()
    
    # Save results
    results = {
        "timestamp": datetime.now().isoformat(),
        "test_type": "is_superseded_flag_validation",
        "summary": {
            "tests_run": tester.tests_run,
            "tests_passed": tester.tests_passed,
            "success_rate": (tester.tests_passed/tester.tests_run*100) if tester.tests_run > 0 else 0,
            "overall_success": success
        },
        "detailed_results": tester.test_results,
        "work_order_id": tester.work_order_id,
        "coil_id": tester.coil_id
    }
    
    with open('/app/is_superseded_test_results.json', 'w') as f:
        json.dump(results, f, indent=2)
    
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())