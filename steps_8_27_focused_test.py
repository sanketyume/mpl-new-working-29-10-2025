import requests
import sys
import json
import time
from datetime import datetime

class Steps8To27Tester:
    def __init__(self, base_url="https://pwa-packing-workflow.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        
        # Test user credentials
        self.test_users = {
            "operator": {"username": "operator", "password": "Operator123!"},
            "supervisor": {"username": "supervisor", "password": "Supervisor123!"},
            "admin": {"username": "admin", "password": "admin123"}
        }

    def run_test(self, name, method, endpoint, expected_status, data=None, user_role=None):
        """Run a single API test"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}
        
        if user_role and user_role in self.tokens:
            headers['Authorization'] = f'Bearer {self.tokens[user_role]}'

        self.tests_run += 1
        print(f"\n🔍 {name}...")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=15)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=15)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ PASSED - Status: {response.status_code}")
                try:
                    response_data = response.json() if response.content else {}
                except:
                    response_data = {}
            else:
                print(f"❌ FAILED - Expected {expected_status}, got {response.status_code}")
                try:
                    error_detail = response.json().get('detail', 'No detail')
                    print(f"   Error: {error_detail}")
                except:
                    print(f"   Response: {response.text[:300]}")
                response_data = {}

            self.test_results.append({
                "name": name,
                "success": success,
                "status": response.status_code,
                "expected": expected_status
            })

            return success, response_data

        except Exception as e:
            print(f"❌ FAILED - Error: {str(e)}")
            self.test_results.append({
                "name": name,
                "success": False,
                "error": str(e)
            })
            return False, {}

    def authenticate(self):
        """Authenticate test users"""
        print("🔐 Authenticating users...")
        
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
            else:
                return False
        return True

    def create_fresh_work_order(self):
        """Create a fresh work order for testing"""
        print("🏗️ Creating fresh work order...")
        
        # Create unique coil ID
        timestamp = int(time.time()) % 100000
        coil_id = f"24AC{timestamp}"
        
        # Create coil
        success, response = self.run_test(
            f"Create Test Coil {coil_id}",
            "POST",
            "coils/create-manual",
            200,
            data={
                "coil_id": coil_id,
                "thickness": 3.6,
                "width": 1250.0,
                "diameter": 1500.0,
                "net_weight": 23.6,
                "packing_style": "DOM1",
                "customer": "Test Corp",
                "order_number": f"ORD-{timestamp}"
            },
            user_role='admin'
        )
        
        if not success:
            return None, None
            
        # Assign to MPL
        success, response = self.run_test(
            f"Assign Coil {coil_id}",
            "POST",
            "work-orders/assign",
            200,
            data={
                "coil_ids": [coil_id],
                "mpl": "MPL3"
            },
            user_role='admin'
        )
        
        if not success:
            return None, None
            
        return coil_id, self.get_work_order_id(coil_id)

    def get_work_order_id(self, coil_id):
        """Get work order ID for a coil"""
        success, work_orders = self.run_test(
            "Get Work Orders",
            "GET",
            "work-orders",
            200,
            user_role='operator'
        )
        
        if success:
            for wo in work_orders:
                if wo.get('coil_id') == coil_id:
                    return wo.get('id')
        return None

    def start_packing_to_step_8(self, coil_id, work_order_id):
        """Start packing and progress to Step 8"""
        print(f"🚀 Starting packing for {coil_id}...")
        
        # Start packing
        success, response = self.run_test(
            "Start Packing",
            "POST",
            "packing/start",
            200,
            data={
                "work_order_id": work_order_id,
                "mpl": "MPL3",
                "station": "MPS15"
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Execute Steps 3-7
        steps_data = {
            3: {"scan": f"{coil_id} 3.6X1250X1500 23.6", "scan_type": "COIL"},
            4: {"weight": 23.6, "device": "Scale-001"},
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
                    "work_order_id": work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_step_8_tri_scan(self, coil_id, work_order_id):
        """Test Step 8: Tri-Scan validation"""
        print("🎯 Testing Step 8: Tri-Scan...")
        
        # Test 1: Valid tri-scan with OD==ID
        success, response = self.run_test(
            "Step 8 - Valid Tri-Scan (OD==ID)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 8,
                "data": {
                    "scans": [
                        {"type": "ID", "barcode": coil_id},
                        {"type": "STATION", "barcode": "MPL3 MPS15"},
                        {"type": "OD", "barcode": coil_id}
                    ]
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test 2: Invalid tri-scan with OD!=ID (should fail)
        success, response = self.run_test(
            "Step 8 - Invalid Tri-Scan (OD!=ID)",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": work_order_id,
                "step_number": 8,
                "data": {
                    "scans": [
                        {"type": "ID", "barcode": coil_id},
                        {"type": "STATION", "barcode": "MPL3 MPS15"},
                        {"type": "OD", "barcode": "DIFFERENT_COIL"}
                    ]
                }
            },
            user_role='operator'
        )
        
        return success

    def test_steps_9_to_13(self, work_order_id):
        """Test Steps 9-13: System validation and confirmations"""
        print("🎯 Testing Steps 9-13...")
        
        steps_data = {
            9: {},  # System validation
            10: {"photos": ["photo1.jpg", "photo2.jpg"]},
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
                    "work_order_id": work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_step_14_manual_data(self, coil_id, work_order_id):
        """Test Step 14: Manual data entry validation"""
        print("🎯 Testing Step 14: Manual Data Entry...")
        
        # Test 1: Valid manual data (exact match)
        success, response = self.run_test(
            "Step 14 - Valid Manual Data",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 14,
                "data": {
                    "manual_data": {
                        "coilNo": coil_id,
                        "thickness": "3.6",
                        "width": "1250"
                    }
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test 2: Invalid manual data (wrong thickness - should fail)
        success, response = self.run_test(
            "Step 14 - Invalid Manual Data (Wrong Thickness)",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": work_order_id,
                "step_number": 14,
                "data": {
                    "manual_data": {
                        "coilNo": coil_id,
                        "thickness": "3.7",  # Wrong thickness
                        "width": "1250"
                    }
                }
            },
            user_role='operator'
        )
        
        return success

    def test_steps_15_to_19(self, coil_id, work_order_id):
        """Test Steps 15-19: Duo-scan and confirmations"""
        print("🎯 Testing Steps 15-19...")
        
        steps_data = {
            15: {
                "scans": [
                    {"type": "JACKET", "barcode": "JAC001"},
                    {"type": "OD", "barcode": coil_id}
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
                    "work_order_id": work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_step_20_weight_tolerance(self, work_order_id):
        """Test Step 20: Weight tolerance and supervisor override"""
        print("🎯 Testing Step 20: Weight Tolerance...")
        
        # Test 1: Valid weight within tolerance
        success, response = self.run_test(
            "Step 20 - Valid Weight (Within ±2%)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "JAC001"}],
                    "weight": 24.1  # +2.1% from 23.6t
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test 2: Weight outside tolerance (should require supervisor override)
        success, response = self.run_test(
            "Step 20 - Weight Outside Tolerance",
            "POST",
            "packing/execute-step",
            400,
            data={
                "work_order_id": work_order_id,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "JAC001"}],
                    "weight": 30.0  # Way outside tolerance
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Test 3: Supervisor override with valid PIN
        success, response = self.run_test(
            "Step 20 - Supervisor Override (Valid PIN)",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 20,
                "data": {
                    "scans": [{"type": "JACKET", "barcode": "JAC001"}],
                    "weight": 30.0
                },
                "supervisor_override": {
                    "pin": "0000",
                    "reason": "Weight variance approved for testing"
                }
            },
            user_role='operator'
        )
        
        return success

    def test_steps_21_to_27(self, coil_id, work_order_id):
        """Test Steps 21-27: Final steps including FG generation"""
        print("🎯 Testing Steps 21-27...")
        
        # Step 21
        success, response = self.run_test(
            "Execute Step 21",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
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
                "work_order_id": work_order_id,
                "step_number": 22,
                "data": {}
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Get FG code from response
        fg_code = response.get('fg_code', f'FG{coil_id}')
        print(f"   Generated FG Code: {fg_code}")
        
        # Step 23: Duo-scan FG + Jacket
        success, response = self.run_test(
            "Execute Step 23 - FG + Jacket Scan",
            "POST",
            "packing/execute-step",
            200,
            data={
                "work_order_id": work_order_id,
                "step_number": 23,
                "data": {
                    "scans": [
                        {"type": "FG", "barcode": fg_code},
                        {"type": "JACKET", "barcode": "JAC001"}
                    ]
                }
            },
            user_role='operator'
        )
        
        if not success:
            return False
            
        # Steps 24-27
        final_steps = {
            24: {},  # System validation
            25: {"confirmation": True},
            26: {"photos": ["final_photo.jpg"]},
            27: {}  # Close session & release station
        }
        
        for step_num, step_data in final_steps.items():
            success, response = self.run_test(
                f"Execute Step {step_num}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": work_order_id,
                    "step_number": step_num,
                    "data": step_data
                },
                user_role='operator'
            )
            
            if not success:
                return False
                
        return True

    def test_database_integrity(self, coil_id, work_order_id):
        """Test database integrity after completion"""
        print("🎯 Testing Database Integrity...")
        
        # Check work order completion
        success, work_orders = self.run_test(
            "Check Work Order Completion",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )
        
        if success:
            for wo in work_orders:
                if wo.get('id') == work_order_id:
                    if wo.get('packing_status') == 'COMPLETED':
                        print(f"   ✅ Work order marked as COMPLETED")
                    else:
                        print(f"   ❌ Work order status: {wo.get('packing_status')}")
                        return False
                    break
        
        # Check step data completeness
        success, step_data = self.run_test(
            "Check Step Data Completeness",
            "GET",
            f"packing/step-data/{work_order_id}",
            200,
            user_role='admin'
        )
        
        if success:
            scans = step_data.get('scans', [])
            weights = step_data.get('weights', [])
            photos = step_data.get('photos', [])
            
            print(f"   ✅ Scans recorded: {len(scans)}")
            print(f"   ✅ Weights recorded: {len(weights)}")
            print(f"   ✅ Photos recorded: {len(photos)}")
            
            # Check for NULL values in critical fields
            null_issues = []
            for scan in scans:
                if not scan.get('barcode') or not scan.get('scan_type'):
                    null_issues.append("Scan missing barcode or type")
                    
            for weight in weights:
                if not weight.get('weight_value') or not weight.get('weight_type'):
                    null_issues.append("Weight missing value or type")
                    
            if null_issues:
                print(f"   ❌ NULL value issues: {null_issues}")
                return False
            else:
                print(f"   ✅ No NULL values detected")
        
        return success

    def run_comprehensive_test(self):
        """Run the complete test suite"""
        print("🎯 STARTING COMPREHENSIVE STEPS 8-27 TESTING")
        print("=" * 60)
        
        # Authenticate
        if not self.authenticate():
            print("❌ Authentication failed")
            return False
            
        # Create fresh work order
        coil_id, work_order_id = self.create_fresh_work_order()
        if not coil_id or not work_order_id:
            print("❌ Failed to create work order")
            return False
            
        print(f"✅ Created work order {work_order_id} for coil {coil_id}")
        
        # Start packing and progress to Step 8
        if not self.start_packing_to_step_8(coil_id, work_order_id):
            print("❌ Failed to reach Step 8")
            return False
            
        # Run all test phases
        test_phases = [
            ("Step 8 Tri-Scan", lambda: self.test_step_8_tri_scan(coil_id, work_order_id)),
            ("Steps 9-13", lambda: self.test_steps_9_to_13(work_order_id)),
            ("Step 14 Manual Data", lambda: self.test_step_14_manual_data(coil_id, work_order_id)),
            ("Steps 15-19", lambda: self.test_steps_15_to_19(coil_id, work_order_id)),
            ("Step 20 Weight Tolerance", lambda: self.test_step_20_weight_tolerance(work_order_id)),
            ("Steps 21-27", lambda: self.test_steps_21_to_27(coil_id, work_order_id)),
            ("Database Integrity", lambda: self.test_database_integrity(coil_id, work_order_id))
        ]
        
        failed_phases = []
        
        for phase_name, test_func in test_phases:
            print(f"\n{'='*20} {phase_name} {'='*20}")
            try:
                if not test_func():
                    failed_phases.append(phase_name)
                    print(f"❌ {phase_name} FAILED")
                else:
                    print(f"✅ {phase_name} PASSED")
            except Exception as e:
                print(f"❌ {phase_name} failed with exception: {str(e)}")
                failed_phases.append(phase_name)
        
        # Print results
        print(f"\n{'='*60}")
        print(f"📊 FINAL RESULTS:")
        print(f"   Total API Calls: {self.tests_run}")
        print(f"   Successful Calls: {self.tests_passed}")
        print(f"   Success Rate: {(self.tests_passed/self.tests_run*100):.1f}%")
        print(f"   Test Coil: {coil_id}")
        print(f"   Work Order: {work_order_id}")
        
        if failed_phases:
            print(f"\n❌ FAILED PHASES: {', '.join(failed_phases)}")
        else:
            print(f"\n✅ ALL PHASES PASSED!")
            
        return len(failed_phases) == 0

def main():
    tester = Steps8To27Tester()
    success = tester.run_comprehensive_test()
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())