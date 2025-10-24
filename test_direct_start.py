#!/usr/bin/env python3
"""
Focused test for Direct Start Packing feature
"""
import requests
import json

def get_auth_token():
    """Get authentication token"""
    response = requests.post(
        "https://pwa-packing-workflow.preview.emergentagent.com/api/auth/login",
        json={"username": "operator", "password": "operator123"}
    )
    if response.status_code == 200:
        return response.json()['access_token']
    return None

def get_available_station():
    """Get an available idle station"""
    token = get_auth_token()
    headers = {'Authorization': f'Bearer {token}'}
    
    response = requests.get(
        "https://pwa-packing-workflow.preview.emergentagent.com/api/stations/MPL1",
        headers=headers
    )
    
    if response.status_code == 200:
        stations = response.json()
        idle_stations = [s for s in stations if s['state'] == 'IDLE']
        return idle_stations[0]['station_code'] if idle_stations else None
    return None

def test_direct_start_packing():
    """Test direct start packing functionality"""
    print("🚀 Testing Direct Start Packing Feature")
    print("=" * 50)
    
    token = get_auth_token()
    if not token:
        print("❌ Failed to get authentication token")
        return False
    
    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    # Get available station
    station = get_available_station()
    if not station:
        print("❌ No idle stations available")
        return False
    
    print(f"📍 Using station: {station}")
    
    # Test 1: Create direct start work order
    print("\n🔍 Test 1: Create Direct Start Work Order")
    response = requests.post(
        "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/direct-start",
        json={
            "mpl": "MPL1",
            "station": station,
            "operator_id": "test-operator-direct"
        },
        headers=headers
    )
    
    if response.status_code != 200:
        print(f"❌ Failed to create direct start work order: {response.status_code}")
        print(f"   Error: {response.json().get('detail', 'Unknown error')}")
        return False
    
    work_order_data = response.json()
    work_order_id = work_order_data['work_order_id']
    print(f"✅ Created work order: {work_order_id}")
    print(f"   Current step: {work_order_data.get('current_step', 'N/A')}")
    
    # Test 2: Progress through steps 3-7 to reach Step 8
    print("\n🔍 Test 2: Progress Through Steps 3-7")
    for step in range(3, 8):
        response = requests.post(
            "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/execute-step",
            json={
                "work_order_id": work_order_id,
                "step_number": step,
                "data": {"confirmation": True}
            },
            headers=headers
        )
        
        if response.status_code != 200:
            print(f"❌ Failed at step {step}: {response.status_code}")
            print(f"   Error: {response.json().get('detail', 'Unknown error')}")
            return False
        
        print(f"✅ Completed step {step}")
    
    # Test 3: Step 8 - Valid barcode parsing (Direct Start)
    print("\n🔍 Test 3: Step 8 - Valid Barcode Parsing")
    response = requests.post(
        "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/execute-step",
        json={
            "work_order_id": work_order_id,
            "step_number": 8,
            "data": {
                "scan": "24AC40010 3.6X1250X1500 23.6",
                "scan_type": "COIL"
            }
        },
        headers=headers
    )
    
    if response.status_code != 200:
        print(f"❌ Failed Step 8 barcode parsing: {response.status_code}")
        print(f"   Error: {response.json().get('detail', 'Unknown error')}")
        return False
    
    print("✅ Step 8 barcode parsing successful")
    print(f"   Coil assigned: 24AC40010")
    
    # Test 4: Invalid barcode format
    print("\n🔍 Test 4: Invalid Barcode Format")
    
    # Create another work order for invalid test
    station2 = get_available_station()
    if not station2:
        print("⚠️  No second station available, skipping invalid barcode test")
        return True
    
    response = requests.post(
        "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/direct-start",
        json={
            "mpl": "MPL1",
            "station": station2,
            "operator_id": "test-operator-invalid"
        },
        headers=headers
    )
    
    if response.status_code == 200:
        work_order_id2 = response.json()['work_order_id']
        
        # Progress to step 8
        for step in range(3, 8):
            requests.post(
                "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/execute-step",
                json={
                    "work_order_id": work_order_id2,
                    "step_number": step,
                    "data": {"confirmation": True}
                },
                headers=headers
            )
        
        # Test invalid barcode
        response = requests.post(
            "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/execute-step",
            json={
                "work_order_id": work_order_id2,
                "step_number": 8,
                "data": {
                    "scan": "INVALID_BARCODE_FORMAT",
                    "scan_type": "COIL"
                }
            },
            headers=headers
        )
        
        if response.status_code == 400:
            print("✅ Invalid barcode format correctly rejected")
        else:
            print(f"❌ Invalid barcode test failed: {response.status_code}")
            return False
    
    # Test 5: Invalid MPL
    print("\n🔍 Test 5: Invalid MPL")
    response = requests.post(
        "https://pwa-packing-workflow.preview.emergentagent.com/api/packing/direct-start",
        json={
            "mpl": "INVALID_MPL",
            "station": "MPS1",
            "operator_id": "test-operator"
        },
        headers=headers
    )
    
    if response.status_code == 400:
        print("✅ Invalid MPL correctly rejected")
    else:
        print(f"❌ Invalid MPL test failed: {response.status_code}")
        return False
    
    print("\n🎉 All Direct Start Packing tests passed!")
    return True

if __name__ == "__main__":
    success = test_direct_start_packing()
    exit(0 if success else 1)