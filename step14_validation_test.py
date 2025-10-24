#!/usr/bin/env python3
"""
CRITICAL VALIDATION BUG TEST - Step 14 Precision Issue

This test reproduces the exact bug reported by the user:
- Entering thickness 3.61 when actual is 3.6 (should FAIL but currently PASSES)
- Entering width 1251 when actual is 1250 (should FAIL but currently PASSES)
- Entering thickness 3.60 when actual is 3.6 (should PASS - numeric equivalence)
"""

import requests
import json
import sys
from datetime import datetime

class Step14ValidationTester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.token = None
        self.test_results = []
        
    def authenticate(self):
        """Authenticate as admin to create test data"""
        print("🔐 Authenticating as admin...")
        
        response = requests.post(f"{self.base_url}/auth/login", json={
            "username": "admin",
            "password": "admin123"
        })
        
        if response.status_code == 200:
            self.token = response.json()['access_token']
            print("✅ Authentication successful")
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
    
    def create_test_coil(self):
        """Create a test coil with specific dimensions for the bug test"""
        print("\n📦 Creating test coil with thickness=3.6, width=1250.0...")
        
        # Use timestamp and random number to make coil ID unique
        import time
        import random
        timestamp = int(time.time())
        random_num = random.randint(1000, 9999)
        self.test_coil_id = f"BUG14T{timestamp}{random_num}"
        
        coil_data = {
            "coil_id": self.test_coil_id,
            "thickness": 3.6,  # This is the key value for testing
            "width": 1250.0,   # This is the key value for testing
            "diameter": 1500.0,
            "net_weight": 23.6,
            "packing_style": "DOM1",
            "customer": "Test Customer",
            "order_number": "TEST-ORDER-14"
        }
        
        response = requests.post(
            f"{self.base_url}/coils/create-manual",
            json=coil_data,
            headers=self.get_headers()
        )
        
        if response.status_code == 200:
            print(f"✅ Test coil created: {coil_data['coil_id']}")
            print(f"   Thickness: {coil_data['thickness']}mm")
            print(f"   Width: {coil_data['width']}mm")
            return True
        else:
            print(f"❌ Failed to create test coil: {response.status_code}")
            try:
                print(f"   Error: {response.json().get('detail', 'Unknown error')}")
            except:
                print(f"   Response: {response.text}")
            return False
    
    def assign_coil_to_work_order(self):
        """Assign the test coil to a work order"""
        print("\n📋 Assigning test coil to work order...")
        
        response = requests.post(
            f"{self.base_url}/work-orders/assign",
            json={
                "coil_ids": [self.test_coil_id],
                "mpl": "MPL1"
            },
            headers=self.get_headers()
        )
        
        if response.status_code == 200:
            print("✅ Test coil assigned to work order")
            return True
        else:
            print(f"❌ Failed to assign coil: {response.status_code}")
            return False
    
    def start_packing_workflow(self):
        """Start packing workflow and progress to Step 14"""
        print("\n🚀 Starting packing workflow...")
        
        # Get work orders to find our test coil
        response = requests.get(f"{self.base_url}/work-orders", headers=self.get_headers())
        if response.status_code != 200:
            print("❌ Failed to get work orders")
            return None
            
        work_orders = response.json()
        test_wo = None
        
        for wo in work_orders:
            if wo.get('coil_id') == self.test_coil_id and wo.get('packing_status') == 'NOT_STARTED':
                test_wo = wo
                break
        
        if not test_wo:
            print("❌ Test work order not found")
            return None
        
        work_order_id = test_wo['id']
        print(f"✅ Found test work order: {work_order_id}")
        
        # Try different stations until we find an available one
        available_station = None
        for station_num in range(10, 20):  # Try MPS10-MPS19
            station_code = f"MPS{station_num}"
            start_response = requests.post(
                f"{self.base_url}/packing/start",
                json={
                    "work_order_id": work_order_id,
                    "mpl": "MPL1",
                    "station": station_code,
                    "operator_id": "test-operator-step14"
                },
                headers=self.get_headers()
            )
            
            if start_response.status_code == 200:
                available_station = station_code
                print(f"✅ Packing started successfully on station {station_code}")
                break
            elif start_response.status_code == 400:
                # Try next station
                continue
        
        if not available_station:
            print("❌ No available stations found")
            return None
        
        # Update the station barcode for Step 8
        station_barcode = f"MPL1 {available_station}"
        
        # Progress through steps 3-13 to reach Step 14
        print("⏭️ Progressing through steps 3-13...")
        
        for step in range(3, 14):
            step_data = {"confirmation": True}
            
            # Special handling for Step 3 (coil scan)
            if step == 3:
                step_data = {"scan": f"{self.test_coil_id} 3.6X1250X1500 23.6"}
            
            # Special handling for Step 4 (weight)
            elif step == 4:
                step_data = {"weight": 23.6, "scale_device": "SCALE_01"}
            
            # Special handling for Step 8 (tri-scan)
            elif step == 8:
                step_data = {
                    "scans": [
                        {"type": "OD", "barcode": f"{self.test_coil_id} 3.6X1250X1500 23.6"},
                        {"type": "ID", "barcode": f"{self.test_coil_id} 3.6X1250X1500 23.6"},
                        {"type": "STATION", "barcode": station_barcode}
                    ]
                }
            
            # Skip Step 9 validation if it fails due to barcode uniqueness
            elif step == 9:
                # Try validation step first
                response = requests.post(
                    f"{self.base_url}/packing/validate-step/{work_order_id}/{step}",
                    headers=self.get_headers()
                )
                
                if response.status_code == 200:
                    # Validation passed, proceed normally
                    step_data = {"confirmation": True}
                else:
                    # Validation failed, skip by manually updating work order step
                    print(f"   ⚠️ Step {step} validation failed, skipping to continue test...")
                    # Manually advance the step by calling a simple confirmation
                    step_data = {"confirmation": True}
            
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": work_order_id,
                    "step_number": step,
                    "data": step_data
                },
                headers=self.get_headers()
            )
            
            if response.status_code != 200:
                # For Step 9, try with supervisor override to bypass validation
                if step == 9:
                    print(f"   ⚠️ Step {step} failed, trying with supervisor override...")
                    override_response = requests.post(
                        f"{self.base_url}/packing/execute-step",
                        json={
                            "work_order_id": work_order_id,
                            "step_number": step,
                            "data": step_data,
                            "supervisor_override": {
                                "pin": "0000",
                                "reason": "Test bypass for Step 14 validation testing"
                            }
                        },
                        headers=self.get_headers()
                    )
                    
                    if override_response.status_code == 200:
                        print(f"   ✅ Step {step} completed with supervisor override")
                        continue
                
                print(f"❌ Failed at step {step}: {response.status_code}")
                try:
                    error_detail = response.json().get('detail', 'Unknown error')
                    print(f"   Error: {error_detail}")
                except:
                    print(f"   Response: {response.text}")
                return None
            
            print(f"   ✅ Step {step} completed")
        
        print("✅ Successfully reached Step 14")
        return work_order_id
    
    def test_step14_validation_bug(self, work_order_id):
        """Test the specific Step 14 validation bug scenarios"""
        print("\n🐛 Testing Step 14 Validation Bug Scenarios...")
        print("=" * 60)
        
        test_cases = [
            {
                "name": "BUG TEST 1: thickness 3.61 vs actual 3.6 (should FAIL)",
                "manual_data": {
                    "coilNo": self.test_coil_id,
                    "thickness": "3.61",  # String input as from frontend
                    "width": "1250"       # Correct width
                },
                "expected_result": "FAIL",
                "description": "User reports this PASSES but should FAIL"
            },
            {
                "name": "BUG TEST 2: width 1251 vs actual 1250 (should FAIL)", 
                "manual_data": {
                    "coilNo": self.test_coil_id,
                    "thickness": "3.6",   # Correct thickness
                    "width": "1251"       # String input as from frontend
                },
                "expected_result": "FAIL",
                "description": "User reports this PASSES but should FAIL"
            },
            {
                "name": "CORRECT TEST: thickness 3.60 vs actual 3.6 (should PASS)",
                "manual_data": {
                    "coilNo": self.test_coil_id, 
                    "thickness": "3.60",  # Numeric equivalence
                    "width": "1250"       # Correct width
                },
                "expected_result": "PASS",
                "description": "This should correctly PASS (numeric equivalence)"
            },
            {
                "name": "CONTROL TEST: All exact matches (should PASS)",
                "manual_data": {
                    "coilNo": self.test_coil_id,
                    "thickness": "3.6",   # Exact match
                    "width": "1250"       # Exact match  
                },
                "expected_result": "PASS",
                "description": "Control test - all values match exactly"
            }
        ]
        
        bug_found = False
        
        for i, test_case in enumerate(test_cases, 1):
            print(f"\n🧪 Test Case {i}: {test_case['name']}")
            print(f"   Description: {test_case['description']}")
            print(f"   Input Data: {test_case['manual_data']}")
            print(f"   Expected: {test_case['expected_result']}")
            
            # Make the API call
            response = requests.post(
                f"{self.base_url}/packing/execute-step",
                json={
                    "work_order_id": work_order_id,
                    "step_number": 14,
                    "data": {
                        "manual_data": test_case['manual_data']
                    }
                },
                headers=self.get_headers()
            )
            
            # Analyze the result
            if response.status_code == 200:
                actual_result = "PASS"
                print(f"   ✅ API Result: PASS (Status 200)")
                
                # Print validation details if available
                try:
                    response_data = response.json()
                    if 'validation_status' in response_data:
                        validation = response_data['validation_status']
                        print(f"   📊 Validation Details:")
                        print(f"      - Coil Number Match: {validation.get('coil_number_match')}")
                        print(f"      - Thickness Match: {validation.get('thickness_match')}")
                        print(f"      - Width Match: {validation.get('width_match')}")
                except:
                    pass
                    
            else:
                actual_result = "FAIL"
                print(f"   ❌ API Result: FAIL (Status {response.status_code})")
                
                # Print error details
                try:
                    error_detail = response.json().get('detail', 'No detail')
                    print(f"   📋 Error Details: {error_detail}")
                except:
                    print(f"   📋 Raw Response: {response.text[:200]}")
            
            # Check if result matches expectation
            if actual_result == test_case['expected_result']:
                print(f"   ✅ EXPECTED BEHAVIOR: {actual_result}")
            else:
                print(f"   🚨 BUG CONFIRMED: Expected {test_case['expected_result']}, got {actual_result}")
                bug_found = True
                
                # Print detailed analysis for bug cases
                if test_case['expected_result'] == 'FAIL' and actual_result == 'PASS':
                    print(f"   🔍 BUG ANALYSIS:")
                    print(f"      - The validation should have caught the difference")
                    print(f"      - Check comparison logic: float('{test_case['manual_data'].get('thickness', 'N/A')}') vs float(3.6)")
                    print(f"      - Check comparison logic: float('{test_case['manual_data'].get('width', 'N/A')}') vs float(1250.0)")
            
            self.test_results.append({
                "test_case": test_case['name'],
                "input_data": test_case['manual_data'],
                "expected": test_case['expected_result'],
                "actual": actual_result,
                "status_code": response.status_code,
                "bug_confirmed": actual_result != test_case['expected_result']
            })
            
            print("-" * 60)
        
        return bug_found
    
    def print_debug_info(self, work_order_id):
        """Print debug information about the coil data and comparison values"""
        print("\n🔍 DEBUG INFORMATION")
        print("=" * 60)
        
        # Get work order details
        response = requests.get(f"{self.base_url}/work-orders", headers=self.get_headers())
        if response.status_code == 200:
            work_orders = response.json()
            test_wo = None
            
            for wo in work_orders:
                if wo.get('id') == work_order_id:
                    test_wo = wo
                    break
            
            if test_wo and test_wo.get('coil'):
                coil = test_wo['coil']
                print(f"📦 Coil Data from Database:")
                print(f"   - coil_id: {test_wo.get('coil_id')}")
                print(f"   - thickness: {coil.get('thickness')} (type: {type(coil.get('thickness'))})")
                print(f"   - width: {coil.get('width')} (type: {type(coil.get('width'))})")
                
                print(f"\n🧮 Comparison Analysis:")
                print(f"   - float('3.61') = {float('3.61')}")
                print(f"   - float(3.6) = {float(3.6)}")
                print(f"   - float('3.61') == float(3.6): {float('3.61') == float(3.6)}")
                print(f"   - float('3.61') != float(3.6): {float('3.61') != float(3.6)}")
                
                print(f"\n   - float('1251') = {float('1251')}")
                print(f"   - float(1250.0) = {float(1250.0)}")
                print(f"   - float('1251') == float(1250.0): {float('1251') == float(1250.0)}")
                print(f"   - float('1251') != float(1250.0): {float('1251') != float(1250.0)}")
                
                print(f"\n   - float('3.60') = {float('3.60')}")
                print(f"   - float('3.60') == float(3.6): {float('3.60') == float(3.6)}")
    
    def run_complete_test(self):
        """Run the complete Step 14 validation bug test"""
        print("🚀 STEP 14 VALIDATION BUG TEST")
        print("=" * 60)
        print("Testing the exact scenarios reported by the user:")
        print("1. thickness 3.61 vs actual 3.6 (should FAIL but user says PASSES)")
        print("2. width 1251 vs actual 1250 (should FAIL but user says PASSES)")
        print("3. thickness 3.60 vs actual 3.6 (should PASS - numeric equivalence)")
        print("=" * 60)
        
        # Step 1: Authenticate
        if not self.authenticate():
            return False
        
        # Step 2: Create test coil
        if not self.create_test_coil():
            return False
        
        # Step 3: Assign to work order
        if not self.assign_coil_to_work_order():
            return False
        
        # Step 4: Start workflow and progress to Step 14
        work_order_id = self.start_packing_workflow()
        if not work_order_id:
            return False
        
        # Step 5: Print debug info
        self.print_debug_info(work_order_id)
        
        # Step 6: Test the validation bug
        bug_found = self.test_step14_validation_bug(work_order_id)
        
        # Step 7: Print final results
        print("\n📊 FINAL TEST RESULTS")
        print("=" * 60)
        
        if bug_found:
            print("🚨 BUG CONFIRMED: Step 14 validation is not working correctly!")
            print("\nFailed Test Cases:")
            for result in self.test_results:
                if result['bug_confirmed']:
                    print(f"   ❌ {result['test_case']}")
                    print(f"      Expected: {result['expected']}, Got: {result['actual']}")
        else:
            print("✅ No bugs found - Step 14 validation is working correctly")
        
        print(f"\nTest Summary:")
        total_tests = len(self.test_results)
        bugs_found = sum(1 for r in self.test_results if r['bug_confirmed'])
        print(f"   Total Tests: {total_tests}")
        print(f"   Bugs Found: {bugs_found}")
        print(f"   Success Rate: {((total_tests - bugs_found) / total_tests * 100):.1f}%")
        
        return not bug_found

def main():
    tester = Step14ValidationTester()
    success = tester.run_complete_test()
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())