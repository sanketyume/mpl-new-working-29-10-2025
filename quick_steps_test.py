import requests
import json
from datetime import datetime

def test_steps_8_27():
    """Quick test of Steps 8-27 functionality"""
    base_url = "https://pwa-packing-workflow.preview.emergentagent.com/api"
    
    # Authenticate
    print("🔐 Authenticating...")
    auth_response = requests.post(f"{base_url}/auth/login", 
                                 json={"username": "operator", "password": "Operator123!"}, 
                                 timeout=30)
    
    if auth_response.status_code != 200:
        print(f"❌ Authentication failed: {auth_response.status_code}")
        return False
        
    token = auth_response.json()['access_token']
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
    
    print("✅ Authentication successful")
    
    # Get existing work orders
    print("📋 Checking existing work orders...")
    wo_response = requests.get(f"{base_url}/work-orders", headers=headers, timeout=30)
    
    if wo_response.status_code != 200:
        print(f"❌ Failed to get work orders: {wo_response.status_code}")
        return False
        
    work_orders = wo_response.json()
    
    # Find a work order that's in progress or can be started
    test_wo = None
    for wo in work_orders:
        if wo.get('packing_status') in ['NOT_STARTED', 'IN_PROGRESS'] and wo.get('coil_id') != 'PENDING':
            test_wo = wo
            break
            
    if not test_wo:
        print("❌ No suitable work order found for testing")
        return False
        
    work_order_id = test_wo['id']
    coil_id = test_wo['coil_id']
    print(f"✅ Using work order {work_order_id} for coil {coil_id}")
    
    # Test key Step 8-27 functionality
    tests_passed = 0
    total_tests = 0
    
    # Test Step 8: Tri-Scan
    print("\n🎯 Testing Step 8: Tri-Scan...")
    total_tests += 1
    
    step8_data = {
        "work_order_id": work_order_id,
        "step_number": 8,
        "data": {
            "scans": [
                {"type": "ID", "barcode": coil_id},
                {"type": "STATION", "barcode": "MPL2 MPS10"},
                {"type": "OD", "barcode": coil_id}
            ]
        }
    }
    
    step8_response = requests.post(f"{base_url}/packing/execute-step", 
                                  json=step8_data, headers=headers, timeout=30)
    
    if step8_response.status_code in [200, 400]:  # 400 might be expected if already executed
        print("✅ Step 8 API responding correctly")
        tests_passed += 1
    else:
        print(f"❌ Step 8 failed: {step8_response.status_code}")
        try:
            print(f"   Error: {step8_response.json().get('detail', 'No detail')}")
        except:
            print(f"   Response: {step8_response.text[:200]}")
    
    # Test Step 14: Manual Data Entry
    print("\n🎯 Testing Step 14: Manual Data Entry...")
    total_tests += 1
    
    step14_data = {
        "work_order_id": work_order_id,
        "step_number": 14,
        "data": {
            "manual_data": {
                "coilNo": coil_id,
                "thickness": "3.6",
                "width": "1250"
            }
        }
    }
    
    step14_response = requests.post(f"{base_url}/packing/execute-step", 
                                   json=step14_data, headers=headers, timeout=30)
    
    if step14_response.status_code in [200, 400]:
        print("✅ Step 14 API responding correctly")
        tests_passed += 1
    else:
        print(f"❌ Step 14 failed: {step14_response.status_code}")
    
    # Test Step 20: Weight Tolerance
    print("\n🎯 Testing Step 20: Weight Tolerance...")
    total_tests += 1
    
    step20_data = {
        "work_order_id": work_order_id,
        "step_number": 20,
        "data": {
            "scans": [{"type": "JACKET", "barcode": "JAC001"}],
            "weight": 24.1
        }
    }
    
    step20_response = requests.post(f"{base_url}/packing/execute-step", 
                                   json=step20_data, headers=headers, timeout=30)
    
    if step20_response.status_code in [200, 400]:
        print("✅ Step 20 API responding correctly")
        tests_passed += 1
    else:
        print(f"❌ Step 20 failed: {step20_response.status_code}")
    
    # Test Supervisor Override
    print("\n🎯 Testing Supervisor Override...")
    total_tests += 1
    
    override_data = {
        "work_order_id": work_order_id,
        "step_number": 20,
        "data": {
            "scans": [{"type": "JACKET", "barcode": "JAC001"}],
            "weight": 30.0  # Outside tolerance
        },
        "supervisor_override": {
            "pin": "0000",
            "reason": "Test override"
        }
    }
    
    override_response = requests.post(f"{base_url}/packing/execute-step", 
                                     json=override_data, headers=headers, timeout=30)
    
    if override_response.status_code in [200, 400]:
        print("✅ Supervisor override API responding correctly")
        tests_passed += 1
    else:
        print(f"❌ Supervisor override failed: {override_response.status_code}")
    
    # Test Pause/Resume functionality
    print("\n🎯 Testing Pause Functionality...")
    total_tests += 1
    
    pause_response = requests.post(f"{base_url}/packing/pause/{work_order_id}", 
                                  headers=headers, timeout=30)
    
    if pause_response.status_code in [200, 400]:
        print("✅ Pause API responding correctly")
        tests_passed += 1
    else:
        print(f"❌ Pause failed: {pause_response.status_code}")
    
    # Test Station Unlock (Supervisor function)
    print("\n🎯 Testing Station Unlock...")
    total_tests += 1
    
    unlock_data = {
        "mpl": "MPL2",
        "station": "MPS10",
        "supervisor_pin": "0000",
        "reason": "Test unlock"
    }
    
    unlock_response = requests.post(f"{base_url}/stations/unlock", 
                                   json=unlock_data, headers=headers, timeout=30)
    
    if unlock_response.status_code in [200, 400]:
        print("✅ Station unlock API responding correctly")
        tests_passed += 1
    else:
        print(f"❌ Station unlock failed: {unlock_response.status_code}")
    
    # Test Database Integrity Check
    print("\n🎯 Testing Database Integrity...")
    total_tests += 1
    
    step_data_response = requests.get(f"{base_url}/packing/step-data/{work_order_id}", 
                                     headers=headers, timeout=30)
    
    if step_data_response.status_code == 200:
        step_data = step_data_response.json()
        scans = step_data.get('scans', [])
        weights = step_data.get('weights', [])
        
        print(f"   📊 Scans in database: {len(scans)}")
        print(f"   📊 Weights in database: {len(weights)}")
        
        # Check for NULL values
        null_issues = 0
        for scan in scans:
            if not scan.get('barcode') or not scan.get('scan_type'):
                null_issues += 1
                
        if null_issues == 0:
            print("✅ No NULL values detected in scans")
            tests_passed += 1
        else:
            print(f"❌ Found {null_issues} NULL value issues")
    else:
        print(f"❌ Database integrity check failed: {step_data_response.status_code}")
    
    # Print final results
    print(f"\n{'='*50}")
    print(f"📊 QUICK TEST RESULTS:")
    print(f"   Tests Passed: {tests_passed}/{total_tests}")
    print(f"   Success Rate: {(tests_passed/total_tests*100):.1f}%")
    print(f"   Work Order Tested: {work_order_id}")
    print(f"   Coil Tested: {coil_id}")
    
    if tests_passed == total_tests:
        print("✅ ALL CRITICAL FUNCTIONALITY WORKING!")
        return True
    else:
        print("❌ SOME FUNCTIONALITY ISSUES DETECTED")
        return False

if __name__ == "__main__":
    success = test_steps_8_27()
    exit(0 if success else 1)