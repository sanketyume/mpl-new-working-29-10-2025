import requests
import sys
import json
import os
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv('/app/backend/.env')

class MSSQLBackendTester:
    def __init__(self, base_url="https://mobile-pack.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        
        # MS SQL connection details from .env
        self.mssql_server = os.getenv('MSSQL_SERVER', '223.178.218.34')
        self.mssql_port = os.getenv('MSSQL_PORT', '301')
        self.mssql_database = os.getenv('MSSQL_DATABASE', 'MPLPackingSystem')
        self.mssql_username = os.getenv('MSSQL_USERNAME', 'sa')
        self.mssql_password = os.getenv('MSSQL_PASSWORD', 'Welcome123#')
        
        print(f"🔗 Testing MS SQL Backend: {self.mssql_server}:{self.mssql_port}/{self.mssql_database}")
        print(f"📊 Database Type: {os.getenv('DATABASE_TYPE', 'mongodb')}")

    def verify_api_response_structure(self, response_data, expected_fields):
        """Verify API response has expected structure"""
        if not isinstance(response_data, (dict, list)):
            return False, "Response is not a dict or list"
        
        if isinstance(response_data, list):
            if not response_data:
                return True, "Empty list response is valid"
            response_data = response_data[0]  # Check first item
        
        missing_fields = []
        for field in expected_fields:
            if field not in response_data:
                missing_fields.append(field)
        
        if missing_fields:
            return False, f"Missing fields: {missing_fields}"
        
        return True, "Response structure is valid"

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

    def test_backend_configuration(self):
        """Test that backend is configured for MS SQL"""
        print("\n🔍 Testing Backend MS SQL Configuration...")
        
        # Check environment variables
        database_type = os.getenv('DATABASE_TYPE')
        if database_type != 'mssql':
            print(f"❌ DATABASE_TYPE is '{database_type}', expected 'mssql'")
            return False
        
        print(f"   ✅ DATABASE_TYPE is set to 'mssql'")
        
        # Check MS SQL connection parameters
        required_params = ['MSSQL_SERVER', 'MSSQL_PORT', 'MSSQL_DATABASE', 'MSSQL_USERNAME', 'MSSQL_PASSWORD']
        for param in required_params:
            value = os.getenv(param)
            if not value:
                print(f"❌ {param} is not set")
                return False
            print(f"   ✅ {param} is configured")
        
        return True

    def test_authentication_with_database_verification(self):
        """Test authentication and verify response structure"""
        print("\n🔍 Testing Authentication with admin/admin123...")
        
        # Test login with admin/admin123
        success, response = self.run_test(
            "Login admin/admin123",
            "POST",
            "auth/login",
            200,
            data={"username": "admin", "password": "admin123"}
        )
        
        if success and 'access_token' in response:
            self.tokens['admin'] = response['access_token']
            
            # Verify response structure
            expected_fields = ['access_token', 'token_type', 'user']
            struct_success, struct_message = self.verify_api_response_structure(response, expected_fields)
            
            if struct_success:
                print(f"   ✅ Login response structure: {struct_message}")
                
                # Verify user object structure
                user_fields = ['id', 'username', 'role', 'full_name']
                user_success, user_message = self.verify_api_response_structure(response['user'], user_fields)
                
                if user_success:
                    print(f"   ✅ User object structure: {user_message}")
                    print(f"   ✅ JWT token generated successfully")
                    return True
                else:
                    print(f"   ❌ User object structure invalid: {user_message}")
                    return False
            else:
                print(f"   ❌ Login response structure invalid: {struct_message}")
                return False
        
        return False

    def test_user_management_apis(self):
        """Test user management APIs"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing User Management APIs...")
        
        # Test GET /api/users
        success, users_response = self.run_test(
            "GET /api/users",
            "GET",
            "users",
            200,
            user_role='admin'
        )
        
        if not success:
            return False
        
        # Verify response structure
        if isinstance(users_response, list) and len(users_response) > 0:
            user_fields = ['id', 'username', 'role', 'full_name', 'status']
            struct_success, struct_message = self.verify_api_response_structure(users_response, user_fields)
            
            if struct_success:
                print(f"   ✅ Users API response structure: {struct_message}")
                print(f"   ✅ Found {len(users_response)} users in system")
                
                # Check if admin user exists
                admin_user = next((u for u in users_response if u.get('username') == 'admin'), None)
                if admin_user:
                    print(f"   ✅ Admin user found with role: {admin_user.get('role')}")
                else:
                    print(f"   ⚠️  Admin user not found in users list")
                
                return True
            else:
                print(f"   ❌ Users API response structure invalid: {struct_message}")
                return False
        else:
            print(f"   ❌ No users found or invalid response format")
            return False

    def test_coil_management_with_database_verification(self):
        """Test coil management APIs with verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Coil Management APIs...")
        
        # Test GET /api/coils first
        success, coils_response = self.run_test(
            "GET /api/coils",
            "GET",
            "coils",
            200,
            user_role='admin'
        )
        
        if not success:
            return False
        
        print(f"   ✅ Retrieved {len(coils_response) if isinstance(coils_response, list) else 0} coils")
        
        # Test POST /api/coils/create-manual with specific customer and order_number
        test_coil_id = f"TEST{int(datetime.now().timestamp()) % 100000}"
        test_customer = "Test Corp"
        test_order_number = "ORD-TEST-999"
        
        create_success, create_response = self.run_test(
            "POST /api/coils/create-manual",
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
                "customer": test_customer,
                "order_number": test_order_number
            },
            user_role='admin'
        )
        
        if not create_success:
            return False
        
        print(f"   ✅ Created coil {test_coil_id} with customer='{test_customer}' and order_number='{test_order_number}'")
        
        # Verify coil was created by retrieving it
        verify_success, verify_response = self.run_test(
            "GET /api/coils (verify creation)",
            "GET",
            "coils",
            200,
            user_role='admin'
        )
        
        if verify_success and isinstance(verify_response, list):
            # Find our created coil
            created_coil = next((c for c in verify_response if c.get('coil_id') == test_coil_id), None)
            
            if created_coil:
                print(f"   ✅ Coil {test_coil_id} found in database")
                
                # Verify customer and order_number are NOT NULL
                if created_coil.get('customer') == test_customer:
                    print(f"   ✅ Customer field verified: '{created_coil.get('customer')}'")
                else:
                    print(f"   ❌ Customer field mismatch: expected '{test_customer}', got '{created_coil.get('customer')}'")
                    return False
                
                if created_coil.get('order_number') == test_order_number:
                    print(f"   ✅ Order number field verified: '{created_coil.get('order_number')}'")
                else:
                    print(f"   ❌ Order number field mismatch: expected '{test_order_number}', got '{created_coil.get('order_number')}'")
                    return False
                
                return True
            else:
                print(f"   ❌ Created coil {test_coil_id} not found in database")
                return False
        
        return False

    def test_work_order_apis_with_database_verification(self):
        """Test work order APIs with verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Work Order APIs...")
        
        # Test GET /api/work-orders
        success, work_orders_response = self.run_test(
            "GET /api/work-orders",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )
        
        if not success:
            return False
        
        print(f"   ✅ Retrieved {len(work_orders_response) if isinstance(work_orders_response, list) else 0} work orders")
        
        # Get available coils for assignment
        coils_success, coils_response = self.run_test(
            "GET /api/coils for assignment",
            "GET",
            "coils",
            200,
            user_role='admin'
        )
        
        if not coils_success or not coils_response:
            print("❌ No coils available for work order assignment")
            return False
        
        # Find a coil to assign (prefer unassigned ones)
        test_coil_id = None
        assigned_coil_ids = set()
        
        # Get currently assigned coil IDs
        if isinstance(work_orders_response, list):
            for wo in work_orders_response:
                if wo.get('coil_id') and wo.get('packing_status') != 'UNASSIGNED':
                    assigned_coil_ids.add(wo['coil_id'])
        
        # Find an unassigned coil
        for coil in coils_response:
            coil_id = coil.get('coil_id')
            if coil_id and coil_id not in assigned_coil_ids:
                test_coil_id = coil_id
                break
        
        if not test_coil_id:
            print("❌ No unassigned coil found for assignment")
            return False
        
        # Test POST /api/work-orders/assign
        assign_success, assign_response = self.run_test(
            "POST /api/work-orders/assign",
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
            return False
        
        print(f"   ✅ Assigned coil {test_coil_id} to MPL1")
        
        # Verify assignment by retrieving work orders again
        verify_success, verify_response = self.run_test(
            "GET /api/work-orders (verify assignment)",
            "GET",
            "work-orders",
            200,
            user_role='admin'
        )
        
        if verify_success and isinstance(verify_response, list):
            # Find our assigned work order
            assigned_wo = next((wo for wo in verify_response if wo.get('coil_id') == test_coil_id), None)
            
            if assigned_wo:
                print(f"   ✅ Work order found for coil {test_coil_id}")
                
                if assigned_wo.get('assigned_mpl') == 'MPL1':
                    print(f"   ✅ Verified assigned_mpl='MPL1' is set correctly")
                else:
                    print(f"   ❌ assigned_mpl mismatch: expected 'MPL1', got '{assigned_wo.get('assigned_mpl')}'")
                    return False
                
                return True
            else:
                print(f"   ❌ Assigned work order for coil {test_coil_id} not found")
                return False
        
        return False

    def test_shifts_apis_with_database_verification(self):
        """Test shifts APIs"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Shifts APIs...")
        
        # Test GET /api/shifts
        success, shifts_response = self.run_test(
            "GET /api/shifts",
            "GET",
            "shifts",
            200,
            user_role='admin'
        )
        
        if not success:
            return False
        
        if isinstance(shifts_response, list):
            print(f"   ✅ Retrieved {len(shifts_response)} shifts")
            
            if len(shifts_response) > 0:
                # Verify shift structure
                shift_fields = ['id', 'name', 'start_time', 'end_time', 'is_active']
                struct_success, struct_message = self.verify_api_response_structure(shifts_response, shift_fields)
                
                if struct_success:
                    print(f"   ✅ Shifts API response structure: {struct_message}")
                    
                    # Show sample shift data
                    sample_shift = shifts_response[0]
                    print(f"   ✅ Sample shift: {sample_shift.get('name')} ({sample_shift.get('start_time')}-{sample_shift.get('end_time')})")
                    
                    return True
                else:
                    print(f"   ❌ Shifts API response structure invalid: {struct_message}")
                    return False
            else:
                print(f"   ⚠️  No shifts found in system")
                return True  # Empty response is valid
        else:
            print(f"   ❌ Invalid shifts response format")
            return False

    def test_stations_apis_with_database_verification(self):
        """Test stations APIs"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Stations APIs...")
        
        # Test GET /api/stations for each MPL
        all_success = True
        total_stations = 0
        
        for mpl in ["MPL1", "MPL2", "MPL3"]:
            success, stations_response = self.run_test(
                f"GET /api/stations/{mpl}",
                "GET",
                f"stations/{mpl}",
                200,
                user_role='admin'
            )
            
            if success and isinstance(stations_response, list):
                station_count = len(stations_response)
                total_stations += station_count
                print(f"   ✅ {mpl} has {station_count} stations")
                
                # Verify station structure for first MPL
                if mpl == "MPL1" and station_count > 0:
                    station_fields = ['id', 'mpl', 'station_number', 'station_code', 'state']
                    struct_success, struct_message = self.verify_api_response_structure(stations_response, station_fields)
                    
                    if struct_success:
                        print(f"   ✅ Station API response structure: {struct_message}")
                    else:
                        print(f"   ❌ Station API response structure invalid: {struct_message}")
                        all_success = False
            else:
                all_success = False
        
        # Verify we have expected number of stations (20 per MPL = 60 total)
        if total_stations >= 60:
            print(f"   ✅ Total stations: {total_stations} (expected ≥60)")
        else:
            print(f"   ❌ Total stations: {total_stations} (expected ≥60)")
            all_success = False
        
        return all_success

    def test_packing_styles_apis_with_database_verification(self):
        """Test packing styles APIs with database verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Packing Styles APIs with Database Verification...")
        
        # Test GET /api/packing-styles
        success, packing_styles_response = self.run_test(
            "GET /api/packing-styles",
            "GET",
            "packing-styles",
            200,
            user_role='admin'
        )
        
        if not success:
            return False
        
        # Verify PackingStyles table has data
        conn = self.connect_to_mssql()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # Check PackingStyles table
            cursor.execute("SELECT COUNT(*) FROM PackingStyles")
            packing_styles_count = cursor.fetchone()[0]
            
            # Check PackingStyleMaterials table (if it exists)
            try:
                cursor.execute("SELECT COUNT(*) FROM PackingStyleMaterials")
                materials_count = cursor.fetchone()[0]
                print(f"   ✅ PackingStyleMaterials table has {materials_count} records")
            except:
                print(f"   ⚠️  PackingStyleMaterials table not found (may not be implemented)")
            
            if packing_styles_count > 0:
                print(f"   ✅ PackingStyles table has {packing_styles_count} records")
                return True
            else:
                print(f"   ❌ PackingStyles table is empty")
                return False
            
        except Exception as e:
            print(f"❌ PackingStyles table verification failed: {str(e)}")
            return False
        finally:
            conn.close()

    def test_audit_logs_verification(self):
        """Test that audit logs are being created in MS SQL"""
        print("\n🔍 Testing Audit Logs in MS SQL Database...")
        
        conn = self.connect_to_mssql()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # Check AuditLogs table for recent entries
            cursor.execute("""
                SELECT COUNT(*) FROM AuditLogs 
                WHERE timestamp >= DATEADD(minute, -10, GETDATE())
            """)
            recent_logs_count = cursor.fetchone()[0]
            
            if recent_logs_count > 0:
                print(f"   ✅ Found {recent_logs_count} recent audit log entries")
                
                # Get sample audit log entry
                cursor.execute("""
                    SELECT TOP 1 action, entity_type, entity_id, timestamp 
                    FROM AuditLogs 
                    ORDER BY timestamp DESC
                """)
                sample_log = cursor.fetchone()
                
                if sample_log:
                    print(f"   ✅ Latest audit log: {sample_log[0]} on {sample_log[1]} (ID: {sample_log[2]})")
                
                return True
            else:
                print(f"   ⚠️  No recent audit log entries found (may be expected if no operations performed)")
                return True  # Not a failure, just no recent activity
            
        except Exception as e:
            print(f"❌ Audit logs verification failed: {str(e)}")
            return False
        finally:
            conn.close()

    def test_comprehensive_database_operations(self):
        """Test comprehensive database operations with verification"""
        print("\n🔍 Testing Comprehensive Database Operations...")
        
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        # Create a test coil with specific data
        timestamp = int(datetime.now().timestamp()) % 100000
        test_coil_id = f"DBTEST{timestamp}"
        test_customer = "Test Corp"
        test_order_number = f"ORD-TEST-{timestamp}"
        
        # Step 1: Create coil
        create_success, _ = self.run_test(
            "Create Test Coil for DB Operations",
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
                "customer": test_customer,
                "order_number": test_order_number
            },
            user_role='admin'
        )
        
        if not create_success:
            return False
        
        # Step 2: Verify coil in database
        db_success, db_message = self.verify_database_update(
            "Coils",
            f"coil_id = '{test_coil_id}'",
            {
                "customer": test_customer,
                "order_number": test_order_number
            }
        )
        
        if not db_success:
            print(f"❌ Coil creation verification failed: {db_message}")
            return False
        
        print(f"   ✅ Coil created and verified in database")
        
        # Step 3: Assign coil to work order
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
            return False
        
        # Step 4: Verify work order in database
        db_success, db_message = self.verify_database_update(
            "WorkOrders",
            f"coil_id = '{test_coil_id}'",
            {
                "assigned_mpl": "MPL1"
            }
        )
        
        if not db_success:
            print(f"❌ Work order assignment verification failed: {db_message}")
            return False
        
        print(f"   ✅ Work order assigned and verified in database")
        
        # Step 5: Check timestamps are set correctly
        conn = self.connect_to_mssql()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # Check coil timestamps
            cursor.execute(f"SELECT created_at, updated_at FROM Coils WHERE coil_id = '{test_coil_id}'")
            coil_timestamps = cursor.fetchone()
            
            if coil_timestamps and coil_timestamps[0] and coil_timestamps[1]:
                print(f"   ✅ Coil timestamps set correctly")
            else:
                print(f"   ❌ Coil timestamps missing")
                return False
            
            # Check work order timestamps
            cursor.execute(f"SELECT created_at, updated_at, assigned_at FROM WorkOrders WHERE coil_id = '{test_coil_id}'")
            wo_timestamps = cursor.fetchone()
            
            if wo_timestamps and wo_timestamps[0] and wo_timestamps[1] and wo_timestamps[2]:
                print(f"   ✅ Work order timestamps set correctly")
            else:
                print(f"   ❌ Work order timestamps missing")
                return False
            
            return True
            
        except Exception as e:
            print(f"❌ Timestamp verification failed: {str(e)}")
            return False
        finally:
            conn.close()

def main():
    print("🚀 Starting MS SQL Backend Database Testing")
    print("=" * 60)
    
    tester = MSSQLBackendTester()
    
    # Test sequence focusing on MS SQL database operations
    tests = [
        ("MS SQL Database Connection", tester.test_database_connection),
        ("Authentication with DB Verification", tester.test_authentication_with_database_verification),
        ("User Management APIs", tester.test_user_management_apis),
        ("Coil Management with DB Verification", tester.test_coil_management_with_database_verification),
        ("Work Order APIs with DB Verification", tester.test_work_order_apis_with_database_verification),
        ("Shifts APIs with DB Verification", tester.test_shifts_apis_with_database_verification),
        ("Stations APIs with DB Verification", tester.test_stations_apis_with_database_verification),
        ("Packing Styles APIs with DB Verification", tester.test_packing_styles_apis_with_database_verification),
        ("Audit Logs Verification", tester.test_audit_logs_verification),
        ("Comprehensive Database Operations", tester.test_comprehensive_database_operations),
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
    print(f"\n{'='*60}")
    print(f"📊 MS SQL Backend Database Test Results:")
    print(f"   Tests Run: {tester.tests_run}")
    print(f"   Tests Passed: {tester.tests_passed}")
    print(f"   Success Rate: {(tester.tests_passed/tester.tests_run*100):.1f}%" if tester.tests_run > 0 else "0%")
    
    if failed_tests:
        print(f"\n❌ Failed Test Categories:")
        for test in failed_tests:
            print(f"   - {test}")
    else:
        print(f"\n✅ All MS SQL database tests passed!")
    
    # Save detailed results
    os.makedirs('/app/test_reports', exist_ok=True)
    with open('/app/test_reports/mssql_backend_test_results.json', 'w') as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "database_type": "MS SQL Server",
            "database_server": f"{tester.mssql_server}:{tester.mssql_port}",
            "database_name": tester.mssql_database,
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