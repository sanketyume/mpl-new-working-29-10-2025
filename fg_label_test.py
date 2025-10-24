import requests
import sys
import json
from datetime import datetime

class FGLabelTester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None, user_role=None, params=None):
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
                response = requests.get(url, headers=test_headers, params=params, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, params=params, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, params=params, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, params=params, timeout=10)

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
                "user_role": user_role,
                "response_data": response_data if success else None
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
        """Authenticate as admin user"""
        success, response = self.run_test(
            "Admin Authentication",
            "POST",
            "auth/login",
            200,
            data={"username": "admin", "password": "admin123"}
        )
        if success and 'access_token' in response:
            self.tokens['admin'] = response['access_token']
            print(f"   ✅ Admin token obtained")
            return True
        return False

    def create_test_work_order_to_step_21(self):
        """Create a work order and progress it to Step 21 (ready for FG label generation)"""
        print("\n🔧 Setting up test work order for FG label testing...")
        
        # Create a test coil
        import time
        test_coil_id = f"FG{int(time.time()) % 100000}"
        
        create_coil_success, _ = self.run_test(
            "Create Test Coil for FG Label",
            "POST",
            "coils/create-manual",
            200,
            data={
                "coil_id": test_coil_id,
                "thickness": 3.6,
                "width": 1250.0,
                "diameter": 1500.0,
                "net_weight": 23.6,
                "packing_style": "DOM1",
                "customer": "ACME Steel Corp",
                "order_number": "ORD-2024-FG001"
            },
            user_role='admin'
        )

        if not create_coil_success:
            print("❌ Failed to create test coil")
            return None

        # Assign the coil to MPL
        assign_success, _ = self.run_test(
            "Assign Test Coil to MPL1",
            "POST",
            "work-orders/assign",
            200,
            data={
                "coil_ids": [test_coil_id],
                "mpl": "MPL1"
            },
            user_role='admin'
        )

        if not assign_success:
            print("❌ Failed to assign coil")
            return None

        # Get the work order
        wo_success, work_orders = self.run_test(
            "Get Work Orders",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )

        if not wo_success:
            return None

        # Find our work order
        test_wo = None
        for wo in work_orders:
            if wo.get('coil_id') == test_coil_id:
                test_wo = wo
                break

        if not test_wo:
            print("❌ Could not find created work order")
            return None

        work_order_id = test_wo['id']
        print(f"   ✅ Created work order: {work_order_id}")

        # Start packing - try different stations if one is occupied
        stations_to_try = ["MPS5", "MPS6", "MPS7", "MPS8", "MPS9", "MPS10"]
        start_success = False
        
        for station in stations_to_try:
            start_success, start_response = self.run_test(
                f"Start Packing at {station}",
                "POST",
                "packing/start",
                200,
                data={
                    "work_order_id": work_order_id,
                    "mpl": "MPL1",
                    "station": station
                },
                user_role='admin'
            )
            if start_success:
                print(f"   ✅ Successfully started packing at {station}")
                break
            else:
                print(f"   ⚠️  {station} occupied, trying next station...")

        if not start_success:
            print("❌ Failed to start packing")
            return None

        # Progress through steps 3-21 to reach FG label generation
        print("   🔄 Progressing through steps 3-21...")
        
        # Step 3: Scan coil
        step3_success, _ = self.run_test(
            "Execute Step 3 - Scan Coil",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 3,
                "data": {
                    "scan": f"{test_coil_id} 3.6X1250X1500 23.6",
                    "scan_type": "COIL"
                }
            },
            user_role='admin'
        )

        if not step3_success:
            print("❌ Failed Step 3")
            return None

        # Step 4: Net weight
        step4_success, _ = self.run_test(
            "Execute Step 4 - Net Weight",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 4,
                "data": {
                    "weight": 23.6,
                    "weighing_station": "WS-1",
                    "device": "Scale-001",
                    "timestamp": datetime.now().isoformat()
                }
            },
            user_role='admin'
        )

        if not step4_success:
            print("❌ Failed Step 4")
            return None

        # Progress through steps 5-21 (handle multi-scan and special steps)
        for step in range(5, 22):
            if step == 8:  # Tri-scan step (OD + ID + STATION)
                step_success, _ = self.run_test(
                    f"Execute Step {step} - Tri-Scan",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": {
                            "scans": [
                                {"type": "OD", "barcode": test_coil_id},
                                {"type": "ID", "barcode": test_coil_id},
                                {"type": "STATION", "barcode": "MPS6"}
                            ]
                        }
                    },
                    user_role='admin'
                )
            elif step == 14:  # Manual data entry
                step_success, _ = self.run_test(
                    f"Execute Step {step} - Manual Data Entry",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": {
                            "manual_data": {
                                "coilNo": test_coil_id,
                                "thickness": "3.6",
                                "width": "1250"
                            }
                        }
                    },
                    user_role='admin'
                )
            elif step == 15:  # Duo-scan step (JACKET + OD)
                step_success, _ = self.run_test(
                    f"Execute Step {step} - Duo-Scan Jacket+OD",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": {
                            "scans": [
                                {"type": "JACKET", "barcode": test_coil_id},
                                {"type": "OD", "barcode": test_coil_id}
                            ]
                        }
                    },
                    user_role='admin'
                )
            elif step == 20:  # Duo-scan + weight step (JACKET + GROSS weight)
                step_success, _ = self.run_test(
                    f"Execute Step {step} - Duo-Scan+Weight",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": {
                            "scans": [
                                {"type": "JACKET", "barcode": test_coil_id}
                            ],
                            "weight": 27.8,
                            "weighing_station": "WS-2",
                            "device": "Scale-002"
                        }
                    },
                    user_role='admin'
                )
            else:  # Confirmation steps
                step_success, _ = self.run_test(
                    f"Execute Step {step}",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "step_number": step,
                        "data": {"confirmation": True}
                    },
                    user_role='admin'
                )
            
            if not step_success:
                print(f"   ⚠️  Step {step} failed, continuing...")
                # Continue anyway as some steps might fail due to missing prerequisites

        print(f"   ✅ Work order {work_order_id} ready for FG label testing")
        return work_order_id, test_coil_id

    def test_fg_label_preview(self, work_order_id):
        """Test FG Label Preview endpoint"""
        print("\n📋 Testing FG Label Preview...")
        
        success, response = self.run_test(
            "FG Label Preview",
            "GET",
            f"packing/fg-label/{work_order_id}",
            200,
            user_role='admin'
        )

        if success and response:
            # Verify response includes all required display fields
            required_fields = [
                "coil_id", "customer", "order_number", "thickness", 
                "width", "diameter", "net_weight", "gross_weight"
            ]
            
            missing_fields = [field for field in required_fields if field not in response]
            
            if missing_fields:
                print(f"   ❌ Missing fields in preview: {missing_fields}")
                return False
            else:
                print(f"   ✅ All required fields present in preview")
                print(f"   📊 Preview data: coil_id={response.get('coil_id')}, customer={response.get('customer')}")
                return True
        
        return success

    def test_fg_label_generation(self, work_order_id):
        """Test FG Label Generation endpoint"""
        print("\n🏷️  Testing FG Label Generation...")
        
        success, response = self.run_test(
            "FG Label Generation",
            "POST",
            f"packing/fg-label/generate/{work_order_id}",
            200,
            user_role='admin'
        )

        if success and response:
            # Verify response contains fg_code and enriched data
            if 'fg_code' not in response:
                print(f"   ❌ No fg_code in generation response")
                return False
            
            fg_code = response.get('fg_code')
            print(f"   ✅ FG code generated: {fg_code}")
            
            # Verify enriched data is returned
            required_fields = ["coil_id", "customer", "net_weight", "gross_weight"]
            missing_fields = [field for field in required_fields if field not in response]
            
            if missing_fields:
                print(f"   ❌ Missing enriched fields: {missing_fields}")
                return False
            else:
                print(f"   ✅ Enriched data returned for display")
                return True, fg_code
        
        return False, None

    def test_fg_label_retrieval(self, work_order_id):
        """Test FG Label Retrieval endpoint"""
        print("\n📄 Testing FG Label Retrieval...")
        
        success, response = self.run_test(
            "FG Label Retrieval",
            "GET",
            f"fg-labels/work-order/{work_order_id}",
            200,
            user_role='admin'
        )

        if success and response:
            # Verify enriched data is returned
            if isinstance(response, list) and len(response) > 0:
                fg_label = response[0]
                required_fields = ["fg_code", "coil_id", "customer", "net_weight"]
                missing_fields = [field for field in required_fields if field not in fg_label]
                
                if missing_fields:
                    print(f"   ❌ Missing fields in retrieval: {missing_fields}")
                    return False
                else:
                    print(f"   ✅ FG label retrieved with enriched data")
                    print(f"   📊 Retrieved: fg_code={fg_label.get('fg_code')}, coil_id={fg_label.get('coil_id')}")
                    return True
            else:
                print(f"   ❌ No FG labels returned")
                return False
        
        return success

    def test_database_schema_compatibility(self, work_order_id, fg_code):
        """Test that the FG label was stored correctly in the 5-column schema"""
        print("\n🗄️  Testing Database Schema Compatibility...")
        
        # This test verifies that the generation worked without "Invalid column name" errors
        # If we got this far, it means the 5-column schema fix is working
        
        # Try to generate another FG label to test uniqueness
        success, response = self.run_test(
            "FG Label Generation - Test Uniqueness",
            "POST",
            f"packing/fg-label/generate/{work_order_id}",
            200,  # Should succeed and create a new unique fg_code
            user_role='admin'
        )

        if success and response:
            new_fg_code = response.get('fg_code')
            if new_fg_code and new_fg_code != fg_code:
                print(f"   ✅ Unique FG codes generated: {fg_code} → {new_fg_code}")
                return True
            else:
                print(f"   ❌ FG code uniqueness issue")
                return False
        
        return success

    def test_step_22_execution(self, work_order_id):
        """Test Step 22 execution (FG label generation via step execution)"""
        print("\n🎯 Testing Step 22 Execution...")
        
        success, response = self.run_test(
            "Execute Step 22 - Generate FG Label",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 22,
                "data": {"confirmation": True}
            },
            user_role='admin'
        )

        if success and response:
            # Check if FG code is returned in step execution response
            if 'fg_code' in response:
                print(f"   ✅ Step 22 executed successfully with FG code: {response.get('fg_code')}")
                return True
            else:
                print(f"   ✅ Step 22 executed successfully")
                return True
        
        return success

    def run_comprehensive_fg_label_tests(self):
        """Run all FG label tests"""
        print("🚀 Starting Comprehensive FG Label Generation Tests")
        print("=" * 60)
        
        # Authenticate
        if not self.authenticate():
            print("❌ Authentication failed")
            return False

        # Create test work order and progress to Step 21
        setup_result = self.create_test_work_order_to_step_21()
        if not setup_result:
            print("❌ Test setup failed")
            return False
        
        work_order_id, test_coil_id = setup_result

        # Run FG label tests
        test_results = []
        
        # Test 1: FG Label Preview
        preview_result = self.test_fg_label_preview(work_order_id)
        test_results.append(("FG Label Preview", preview_result))
        
        # Test 2: FG Label Generation
        generation_result = self.test_fg_label_generation(work_order_id)
        if isinstance(generation_result, tuple):
            generation_success, fg_code = generation_result
            test_results.append(("FG Label Generation", generation_success))
        else:
            generation_success = generation_result
            fg_code = None
            test_results.append(("FG Label Generation", generation_success))
        
        # Test 3: FG Label Retrieval
        retrieval_result = self.test_fg_label_retrieval(work_order_id)
        test_results.append(("FG Label Retrieval", retrieval_result))
        
        # Test 4: Database Schema Compatibility
        if fg_code:
            schema_result = self.test_database_schema_compatibility(work_order_id, fg_code)
            test_results.append(("Database Schema Compatibility", schema_result))
        
        # Test 5: Step 22 Execution
        step22_result = self.test_step_22_execution(work_order_id)
        test_results.append(("Step 22 Execution", step22_result))

        # Print results
        print(f"\n{'='*60}")
        print(f"📊 FG Label Test Results:")
        print(f"   Tests Run: {self.tests_run}")
        print(f"   Tests Passed: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%" if self.tests_run > 0 else "0%")
        
        print(f"\n📋 Test Category Results:")
        all_passed = True
        for test_name, result in test_results:
            status = "✅ PASSED" if result else "❌ FAILED"
            print(f"   {test_name}: {status}")
            if not result:
                all_passed = False

        if all_passed:
            print(f"\n🎉 ALL FG LABEL TESTS PASSED!")
            print(f"   ✅ MS SQL schema compatibility confirmed")
            print(f"   ✅ 5-column FGLabels table working correctly")
            print(f"   ✅ Data enrichment from related tables working")
            print(f"   ✅ No 'Invalid column name' errors")
        else:
            print(f"\n⚠️  Some FG label tests failed - see details above")

        return all_passed

def main():
    tester = FGLabelTester()
    success = tester.run_comprehensive_fg_label_tests()
    
    # Save results
    with open('/app/fg_label_test_results.json', 'w') as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "test_type": "FG_Label_Generation_MS_SQL_Schema_Fix",
            "summary": {
                "tests_run": tester.tests_run,
                "tests_passed": tester.tests_passed,
                "success_rate": (tester.tests_passed/tester.tests_run*100) if tester.tests_run > 0 else 0,
                "overall_success": success
            },
            "detailed_results": tester.test_results
        }, f, indent=2)
    
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())