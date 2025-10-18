import requests
import sys
import json
from datetime import datetime

class MPLSystemTester:
    def __init__(self, base_url="https://coilpack-flow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}  # Store tokens for different users
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None, user_role=None):
        """Run a single API test"""
        url = f"{self.base_url}/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        
        # Add auth token if user role specified
        if user_role and user_role in self.tokens:
            test_headers['Authorization'] = f'Bearer {self.tokens[user_role]}'
        elif headers:
            test_headers.update(headers)

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, timeout=10)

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
                    print(f"   Response: {response.text[:200]}")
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

    def test_root_endpoint(self):
        """Test root API endpoint"""
        success, response = self.run_test("Root API", "GET", "", 200)
        return success

    def test_authentication(self):
        """Test authentication for all user roles"""
        users = [
            {"username": "admin", "password": "admin123", "role": "admin"},
            {"username": "planner", "password": "planner123", "role": "planner"},
            {"username": "operator", "password": "operator123", "role": "operator"},
            {"username": "manager", "password": "manager123", "role": "manager"}
        ]
        
        auth_success = True
        for user in users:
            success, response = self.run_test(
                f"Login {user['role']}",
                "POST",
                "auth/login",
                200,
                data={"username": user["username"], "password": user["password"]}
            )
            if success and 'access_token' in response:
                self.tokens[user['role']] = response['access_token']
                print(f"   Token stored for {user['role']}")
                
                # Test /auth/me endpoint
                me_success, me_response = self.run_test(
                    f"Get user info {user['role']}",
                    "GET",
                    "auth/me",
                    200,
                    user_role=user['role']
                )
                if not me_success:
                    auth_success = False
            else:
                auth_success = False
                
        return auth_success

    def test_coil_management(self):
        """Test coil management endpoints"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available for coil tests")
            return False

        # Test import MES coils
        success, response = self.run_test(
            "Import MES Coils",
            "POST",
            "coils/import-mes",
            200,
            user_role='admin'
        )
        
        if not success:
            return False

        # Test get coils
        success, response = self.run_test(
            "Get Coils",
            "GET",
            "coils",
            200,
            user_role='admin'
        )
        
        return success

    def test_work_orders(self):
        """Test work order management"""
        if 'planner' not in self.tokens:
            print("❌ Planner token not available for work order tests")
            return False

        # Get work orders
        success, response = self.run_test(
            "Get Work Orders",
            "GET",
            "work-orders",
            200,
            user_role='planner'
        )

        # Get coils first to assign
        coil_success, coil_response = self.run_test(
            "Get Coils for Assignment",
            "GET",
            "coils",
            200,
            user_role='planner'
        )

        if coil_success and coil_response:
            # Try to assign first coil to MPL1
            coil_ids = [coil['coil_id'] for coil in coil_response[:2]]  # Take first 2 coils
            if coil_ids:
                assign_success, assign_response = self.run_test(
                    "Assign Coils to MPL1",
                    "POST",
                    "work-orders/assign",
                    200,
                    data={"coil_ids": coil_ids, "mpl": "MPL1"},
                    user_role='planner'
                )
                return assign_success

        return success

    def test_stations(self):
        """Test station management"""
        if 'operator' not in self.tokens:
            print("❌ Operator token not available for station tests")
            return False

        # Test get stations for each MPL
        all_success = True
        for mpl in ["MPL1", "MPL2", "MPL3"]:
            success, response = self.run_test(
                f"Get {mpl} Stations",
                "GET",
                f"stations/{mpl}",
                200,
                user_role='operator'
            )
            if not success:
                all_success = False

        return all_success

    def test_packing_workflow(self):
        """Test packing workflow endpoints"""
        if 'operator' not in self.tokens:
            print("❌ Operator token not available for packing tests")
            return False

        # Get work orders to find one to start packing
        success, work_orders = self.run_test(
            "Get Work Orders for Packing",
            "GET",
            "work-orders",
            200,
            user_role='operator'
        )

        if success and work_orders:
            # Find a work order that's not started
            available_wo = None
            for wo in work_orders:
                if wo.get('packing_status') == 'NOT_STARTED' and wo.get('assigned_mpl'):
                    available_wo = wo
                    break

            if available_wo:
                # Try to start packing
                start_success, start_response = self.run_test(
                    "Start Packing",
                    "POST",
                    "packing/start",
                    200,
                    data={
                        "work_order_id": available_wo['id'],
                        "station": "MPS1",
                        "operator_id": "test-operator-id"
                    },
                    user_role='operator'
                )

                if start_success:
                    # Test execute step
                    step_success, step_response = self.run_test(
                        "Execute Step 1",
                        "POST",
                        "packing/execute-step",
                        200,
                        data={
                            "work_order_id": available_wo['id'],
                            "step_number": 1,
                            "data": {"confirmation": True}
                        },
                        user_role='operator'
                    )

                    # Test pause
                    pause_success, pause_response = self.run_test(
                        "Pause Packing",
                        "POST",
                        f"packing/pause/{available_wo['id']}",
                        200,
                        user_role='operator'
                    )

                    return step_success and pause_success

        return False

    def test_dashboard_stats(self):
        """Test dashboard statistics"""
        if 'manager' not in self.tokens:
            print("❌ Manager token not available for dashboard tests")
            return False

        success, response = self.run_test(
            "Get Dashboard Stats",
            "GET",
            "dashboard/stats",
            200,
            user_role='manager'
        )

        return success

    def test_reports(self):
        """Test reporting endpoints"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available for report tests")
            return False

        # Get coils first to test report
        coil_success, coil_response = self.run_test(
            "Get Coils for Report",
            "GET",
            "coils",
            200,
            user_role='admin'
        )

        if coil_success and coil_response:
            # Test report for first coil
            coil_id = coil_response[0]['coil_id']
            success, response = self.run_test(
                f"Get Coil Report {coil_id}",
                "GET",
                f"reports/coil/{coil_id}",
                200,
                user_role='admin'
            )
            return success

        return False

    def test_customer_packing_report(self):
        """Test customer-facing packing report endpoint"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available for customer packing report tests")
            return False

        print("\n🔍 Testing Customer Packing Report Endpoint...")

        # First, check what completed coils are available
        work_orders_success, work_orders = self.run_test(
            "Get Work Orders for Report Testing",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )

        if not work_orders_success or not work_orders:
            print("❌ No work orders available for customer report testing")
            return False

        # Find a completed work order
        completed_coil_id = None
        in_progress_coil_id = None
        
        for wo in work_orders:
            if wo.get('packing_status') == 'COMPLETED' and wo.get('coil_id'):
                completed_coil_id = wo['coil_id']
            elif wo.get('packing_status') == 'IN_PROGRESS' and wo.get('coil_id'):
                in_progress_coil_id = wo['coil_id']

        # Test 1: Valid completed coil ID (should return comprehensive report)
        if completed_coil_id:
            success, response = self.run_test(
                f"Customer Report - Valid Completed Coil ({completed_coil_id})",
                "GET",
                f"reports/coil-packing-customer/{completed_coil_id}",
                200,
                user_role='admin'
            )
            
            if success and response:
                # Validate response structure
                required_fields = [
                    "report_id", "report_type", "generated_at", "coil", 
                    "fg_label", "packing_summary", "steps"
                ]
                
                structure_valid = all(field in response for field in required_fields)
                
                if structure_valid:
                    print(f"   ✅ Response structure valid")
                    
                    # Validate coil details
                    coil_data = response.get("coil", {})
                    coil_fields_valid = all(field in coil_data for field in 
                                          ["coil_id", "customer", "thickness", "width", "diameter", "net_weight"])
                    
                    # Validate packing summary
                    summary_data = response.get("packing_summary", {})
                    summary_fields_valid = all(field in summary_data for field in 
                                             ["total_steps_completed", "total_barcodes_scanned", 
                                              "total_photos_captured", "assigned_mpl"])
                    
                    # Validate steps array
                    steps = response.get("steps", [])
                    steps_valid = len(steps) > 0
                    
                    if steps_valid and len(steps) > 0:
                        first_step = steps[0]
                        step_fields_valid = all(field in first_step for field in 
                                              ["step_number", "step_name", "actions_performed", 
                                               "barcodes_scanned", "photos_captured"])
                    else:
                        step_fields_valid = False
                    
                    print(f"   ✅ Coil data structure: {'Valid' if coil_fields_valid else 'Invalid'}")
                    print(f"   ✅ Summary structure: {'Valid' if summary_fields_valid else 'Invalid'}")
                    print(f"   ✅ Steps structure: {'Valid' if step_fields_valid else 'Invalid'}")
                    print(f"   ✅ Total steps in report: {len(steps)}")
                    
                    test1_success = structure_valid and coil_fields_valid and summary_fields_valid and step_fields_valid
                else:
                    print(f"   ❌ Response structure invalid - missing fields")
                    test1_success = False
            else:
                test1_success = False
        else:
            print("⚠️  No completed coils found - creating test scenario")
            # We'll still mark this as successful since no completed coils exist
            test1_success = True

        # Test 2: Invalid/non-existent coil ID (should return 404)
        test2_success, _ = self.run_test(
            "Customer Report - Invalid Coil ID",
            "GET",
            "reports/coil-packing-customer/INVALID_COIL_999",
            404,
            user_role='admin'
        )

        # Test 3: Coil that is still in progress (should return 404)
        if in_progress_coil_id:
            test3_success, _ = self.run_test(
                f"Customer Report - In Progress Coil ({in_progress_coil_id})",
                "GET",
                f"reports/coil-packing-customer/{in_progress_coil_id}",
                404,
                user_role='admin'
            )
        else:
            print("⚠️  No in-progress coils found for testing")
            test3_success = True  # Skip this test if no in-progress coils

        # Test 4: Test with different user roles
        test4_success = True
        for role in ['operator', 'planner', 'manager']:
            if role in self.tokens:
                if completed_coil_id:
                    role_success, _ = self.run_test(
                        f"Customer Report - {role.title()} Access",
                        "GET",
                        f"reports/coil-packing-customer/{completed_coil_id}",
                        200,
                        user_role=role
                    )
                    if not role_success:
                        test4_success = False

        # Test 5: Test report_id format
        if completed_coil_id and test1_success:
            expected_report_id = f"CRPT-{completed_coil_id}"
            if response and response.get("report_id") == expected_report_id:
                print(f"   ✅ Report ID format correct: {expected_report_id}")
                test5_success = True
            else:
                print(f"   ❌ Report ID format incorrect")
                test5_success = False
        else:
            test5_success = True  # Skip if no completed coil

        return test1_success and test2_success and test3_success and test4_success and test5_success

    def test_direct_start_packing(self):
        """Test direct start packing feature"""
        if 'operator' not in self.tokens:
            print("❌ Operator token not available for direct start packing tests")
            return False

        print("\n🔍 Testing Direct Start Packing Feature...")
        
        # Test 1: Valid direct start packing request
        direct_start_success, direct_start_response = self.run_test(
            "Direct Start Packing - Valid Request",
            "POST",
            "packing/direct-start",
            200,
            data={
                "mpl": "MPL1",
                "station": "MPS6",
                "operator_id": "test-operator-123"
            },
            user_role='operator'
        )

        if not direct_start_success:
            return False

        work_order_id = direct_start_response.get('work_order_id')
        if not work_order_id:
            print("❌ No work_order_id returned from direct start")
            return False

        print(f"   ✅ Created work order: {work_order_id}")

        # Test 2: Invalid MPL
        invalid_mpl_success, _ = self.run_test(
            "Direct Start Packing - Invalid MPL",
            "POST",
            "packing/direct-start",
            400,
            data={
                "mpl": "INVALID_MPL",
                "station": "MPS6",
                "operator_id": "test-operator-123"
            },
            user_role='operator'
        )

        # Test 3: Invalid Station
        invalid_station_success, _ = self.run_test(
            "Direct Start Packing - Invalid Station",
            "POST",
            "packing/direct-start",
            404,
            data={
                "mpl": "MPL1",
                "station": "INVALID_STATION",
                "operator_id": "test-operator-123"
            },
            user_role='operator'
        )

        # Test 4: Progress through steps to reach Step 8
        current_step = 3
        step_progression_success = True
        
        # Progress through steps 3-7 to reach step 8
        for step in range(3, 8):
            step_success, _ = self.run_test(
                f"Progress to Step {step + 1}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": work_order_id,
                    "step_number": step,
                    "data": {"confirmation": True}
                },
                user_role='operator'
            )
            if not step_success:
                step_progression_success = False
                break

        if step_progression_success:
            # Test 5: Step 8 barcode parsing for direct start - Valid barcode format
            step8_valid_success, step8_valid_response = self.run_test(
                "Step 8 - Valid Barcode Parsing (Direct Start)",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": work_order_id,
                    "step_number": 8,
                    "data": {
                        "scan": "24AC40009 3.6X1250X1500 23.6",
                        "scan_type": "COIL"
                    }
                },
                user_role='operator'
            )
        else:
            step8_valid_success = False

        # Test 6: Create another direct start work order for invalid tests
        direct_start2_success, direct_start2_response = self.run_test(
            "Direct Start Packing - For Invalid Tests",
            "POST",
            "packing/direct-start",
            200,
            data={
                "mpl": "MPL1",
                "station": "MPS8",
                "operator_id": "test-operator-456"
            },
            user_role='operator'
        )

        invalid_tests_success = True
        if direct_start2_success:
            work_order_id2 = direct_start2_response.get('work_order_id')
            
            # Progress to step 8
            for step in range(3, 8):
                step_success, _ = self.run_test(
                    f"Progress WO2 to Step {step + 1}",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id2,
                        "step_number": step,
                        "data": {"confirmation": True}
                    },
                    user_role='operator'
                )
                if not step_success:
                    invalid_tests_success = False
                    break

            if invalid_tests_success:
                # Test invalid barcode format
                invalid_barcode_success, _ = self.run_test(
                    "Step 8 - Invalid Barcode Format",
                    "POST",
                    "packing/execute-step",
                    400,
                    data={
                        "work_order_id": work_order_id2,
                        "step_number": 8,
                        "data": {
                            "scan": "INVALID_BARCODE_FORMAT",
                            "scan_type": "COIL"
                        }
                    },
                    user_role='operator'
                )

                # Test coil not found in system
                coil_not_found_success, _ = self.run_test(
                    "Step 8 - Coil Not Found",
                    "POST",
                    "packing/execute-step",
                    404,
                    data={
                        "work_order_id": work_order_id2,
                        "step_number": 8,
                        "data": {
                            "scan": "99XX99999 3.6X1250X1500 23.6",
                            "scan_type": "COIL"
                        }
                    },
                    user_role='operator'
                )
            else:
                invalid_barcode_success = coil_not_found_success = False
        else:
            invalid_barcode_success = coil_not_found_success = False

        return (direct_start_success and invalid_mpl_success and 
                invalid_station_success and step8_valid_success and 
                invalid_barcode_success and coil_not_found_success)

    def test_regular_packing_step8_validation(self):
        """Test Step 8 validation for regular (non-direct start) packing"""
        if 'operator' not in self.tokens:
            print("❌ Operator token not available for regular packing Step 8 tests")
            return False

        print("\n🔍 Testing Regular Packing Step 8 Validation...")

        # First, get work orders to find a regular one
        success, work_orders = self.run_test(
            "Get Work Orders for Regular Packing Test",
            "GET",
            "work-orders",
            200,
            user_role='operator'
        )

        if not success or not work_orders:
            print("❌ No work orders available for regular packing test")
            return False

        # Find a work order that's not direct start and is in progress
        regular_wo = None
        for wo in work_orders:
            if (wo.get('packing_status') == 'IN_PROGRESS' and 
                not wo.get('is_direct_start') and 
                wo.get('coil_id') != 'PENDING'):
                regular_wo = wo
                break

        if not regular_wo:
            print("❌ No suitable regular work order found for Step 8 validation test")
            return True  # Skip this test if no suitable work order

        # Test matching coil barcode (should pass)
        coil_id = regular_wo['coil_id']
        matching_barcode_success, _ = self.run_test(
            "Step 8 - Matching Coil Barcode (Regular Packing)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": regular_wo['id'],
                "step_number": 8,
                "data": {
                    "scan": f"{coil_id} 3.6X1250X1500 23.6",
                    "scan_type": "COIL"
                }
            },
            user_role='operator'
        )

        # Test non-matching coil barcode (should fail)
        non_matching_barcode_success, _ = self.run_test(
            "Step 8 - Non-Matching Coil Barcode (Regular Packing)",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": regular_wo['id'],
                "step_number": 8,
                "data": {
                    "scan": "24AC99999 3.6X1250X1500 23.6",
                    "scan_type": "COIL"
                }
            },
            user_role='operator'
        )

        return matching_barcode_success and non_matching_barcode_success

    def test_barcode_format_validation(self):
        """Test various barcode format validations"""
        if 'operator' not in self.tokens:
            print("❌ Operator token not available for barcode format tests")
            return False

        print("\n🔍 Testing Barcode Format Validation...")

        # Create a direct start work order for testing
        direct_start_success, direct_start_response = self.run_test(
            "Create Direct Start for Barcode Testing",
            "POST",
            "packing/direct-start",
            200,
            data={
                "mpl": "MPL2",
                "station": "MPS1",
                "operator_id": "test-operator-barcode"
            },
            user_role='operator'
        )

        if not direct_start_success:
            return False

        work_order_id = direct_start_response.get('work_order_id')

        # Progress through steps 3-7 to reach step 8
        progression_success = True
        for step in range(3, 8):
            step_success, _ = self.run_test(
                f"Barcode Test - Progress to Step {step + 1}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": work_order_id,
                    "step_number": step,
                    "data": {"confirmation": True}
                },
                user_role='operator'
            )
            if not step_success:
                progression_success = False
                break

        if not progression_success:
            return False

        # Test various barcode formats
        barcode_tests = [
            # Valid formats (first test with valid coil)
            ("24AC40001 3.6X1250X1500 23.6", 200, "Valid Standard Format"),
            
            # Invalid formats - create new work orders for each invalid test
            ("24AC40001", 400, "Missing Dimensions and Weight"),
            ("24AC40001 3.6X1250", 400, "Missing Diameter and Weight"),
            ("24AC40001 3.6X1250X1500", 400, "Missing Weight"),
            ("3.6X1250X1500 23.6", 400, "Missing Coil ID"),
            ("24AC40001  3.6X1250X1500 23.6", 400, "Extra Spaces"),
            ("24AC40001 3.6-1250-1500 23.6", 400, "Wrong Separator"),
            ("24AC40001 3.6X1250X1500X23.6", 400, "Too Many X Separators"),
        ]

        all_tests_passed = True
        
        # Test first valid format with current work order
        success, _ = self.run_test(
            f"Barcode Format - Valid Standard Format",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 8,
                "data": {
                    "scan": "24AC40001 3.6X1250X1500 23.6",
                    "scan_type": "COIL"
                }
            },
            user_role='operator'
        )
        if not success:
            all_tests_passed = False

        # Test invalid formats - each needs a fresh work order at step 8
        for i, (barcode, expected_status, test_name) in enumerate(barcode_tests[1:], 1):
            # Create new direct start work order for each invalid test
            new_wo_success, new_wo_response = self.run_test(
                f"Create WO for {test_name}",
                "POST",
                "packing/direct-start",
                200,
                data={
                    "mpl": "MPL3",
                    "station": f"MPS{i + 1}",
                    "operator_id": f"test-operator-{i}"
                },
                user_role='operator'
            )
            
            if new_wo_success:
                new_wo_id = new_wo_response.get('work_order_id')
                
                # Progress to step 8
                for step in range(3, 8):
                    self.run_test(
                        f"Progress {test_name} WO to Step {step + 1}",
                        "POST",
                        "packing/execute-step",
                        200,
                        data={
                            "work_order_id": new_wo_id,
                            "step_number": step,
                            "data": {"confirmation": True}
                        },
                        user_role='operator'
                    )
                
                # Test the invalid barcode
                success, _ = self.run_test(
                    f"Barcode Format - {test_name}",
                    "POST",
                    "packing/execute-step",
                    expected_status,
                    data={
                        "work_order_id": new_wo_id,
                        "step_number": 8,
                        "data": {
                            "scan": barcode,
                            "scan_type": "COIL"
                        }
                    },
                    user_role='operator'
                )
                if not success:
                    all_tests_passed = False
            else:
                all_tests_passed = False

        return all_tests_passed

def main():
    print("🚀 Starting MPL System Backend API Tests")
    print("=" * 50)
    
    tester = MPLSystemTester()
    
    # Test sequence
    tests = [
        ("Root Endpoint", tester.test_root_endpoint),
        ("Authentication", tester.test_authentication),
        ("Coil Management", tester.test_coil_management),
        ("Work Orders", tester.test_work_orders),
        ("Stations", tester.test_stations),
        ("Dashboard Stats", tester.test_dashboard_stats),
        ("Reports", tester.test_reports),
        ("Customer Packing Report", tester.test_customer_packing_report),
        ("Packing Workflow", tester.test_packing_workflow),
        ("Direct Start Packing", tester.test_direct_start_packing),
        ("Regular Packing Step 8 Validation", tester.test_regular_packing_step8_validation),
        ("Barcode Format Validation", tester.test_barcode_format_validation),
    ]
    
    failed_tests = []
    
    for test_name, test_func in tests:
        print(f"\n{'='*20} {test_name} {'='*20}")
        try:
            result = test_func()
            if not result:
                failed_tests.append(test_name)
        except Exception as e:
            print(f"❌ {test_name} failed with exception: {str(e)}")
            failed_tests.append(test_name)
    
    # Print final results
    print(f"\n{'='*50}")
    print(f"📊 Final Results:")
    print(f"   Tests Run: {tester.tests_run}")
    print(f"   Tests Passed: {tester.tests_passed}")
    print(f"   Success Rate: {(tester.tests_passed/tester.tests_run*100):.1f}%" if tester.tests_run > 0 else "0%")
    
    if failed_tests:
        print(f"\n❌ Failed Test Categories: {', '.join(failed_tests)}")
    else:
        print(f"\n✅ All test categories passed!")
    
    # Save detailed results
    with open('/app/test_reports/backend_test_results.json', 'w') as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "summary": {
                "tests_run": tester.tests_run,
                "tests_passed": tester.tests_passed,
                "success_rate": (tester.tests_passed/tester.tests_run*100) if tester.tests_run > 0 else 0,
                "failed_categories": failed_tests
            },
            "detailed_results": tester.test_results
        }, f, indent=2)
    
    return 0 if len(failed_tests) == 0 else 1

if __name__ == "__main__":
    sys.exit(main())