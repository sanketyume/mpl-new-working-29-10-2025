import requests
import json

def test_basic_functionality():
    base_url = "https://pwa-packing-workflow.preview.emergentagent.com/api"
    
    # Authenticate as admin
    response = requests.post(f"{base_url}/auth/login", json={"username": "admin", "password": "admin123"})
    if response.status_code != 200:
        print("❌ Admin authentication failed")
        return False
    
    token = response.json()['access_token']
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
    
    print("✅ Admin authentication successful")
    
    # Test 1: Get users to see what users exist
    response = requests.get(f"{base_url}/users", headers=headers)
    if response.status_code == 200:
        users = response.json()
        print(f"✅ Found {len(users)} users:")
        for user in users:
            print(f"   - {user['username']} ({user['role']})")
    
    # Test 2: Get work orders
    response = requests.get(f"{base_url}/work-orders", headers=headers)
    if response.status_code == 200:
        work_orders = response.json()
        print(f"✅ Found {len(work_orders)} work orders")
    else:
        print(f"❌ Work orders failed: {response.status_code}")
    
    # Test 3: Get stations for MPL1
    response = requests.get(f"{base_url}/stations/MPL1", headers=headers)
    if response.status_code == 200:
        stations = response.json()
        print(f"✅ Found {len(stations)} stations in MPL1")
    else:
        print(f"❌ Stations failed: {response.status_code}")
    
    # Test 4: Test FG label generation with existing work order
    response = requests.get(f"{base_url}/work-orders", headers=headers)
    if response.status_code == 200:
        work_orders = response.json()
        if work_orders:
            wo_id = work_orders[0]['id']
            response = requests.post(f"{base_url}/packing/fg-label/generate/{wo_id}", headers=headers)
            print(f"✅ FG label generation test: {response.status_code} (expected 400 for incomplete work order)")
            if response.status_code == 400:
                error = response.json().get('detail', '')
                if 'Invalid column name' in error:
                    print("❌ CRITICAL: Schema error still present!")
                else:
                    print("✅ No schema error - fix working")
    
    # Test 5: Dashboard stats
    response = requests.get(f"{base_url}/dashboard/stats", headers=headers)
    if response.status_code == 200:
        stats = response.json()
        print(f"✅ Dashboard stats: {stats.get('total_coils', 0)} total coils")
    else:
        print(f"❌ Dashboard stats failed: {response.status_code}")
    
    return True

if __name__ == "__main__":
    test_basic_functionality()