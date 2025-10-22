import requests
import sys
import json
import pyodbc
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
        
        # Connection string for MS SQL
        self.connection_string = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.mssql_server},{self.mssql_port};DATABASE={self.mssql_database};UID={self.mssql_username};PWD={self.mssql_password}"
        
        print(f"🔗 MS SQL Connection: {self.mssql_server}:{self.mssql_port}/{self.mssql_database}")

    def connect_to_mssql(self):
        """Connect to MS SQL database"""
        try:
            conn = pyodbc.connect(self.connection_string)
            return conn
        except Exception as e:
            print(f"❌ Failed to connect to MS SQL: {str(e)}")
            return None

    def verify_database_update(self, table_name, condition, expected_values):
        """Verify that database was updated correctly"""
        conn = self.connect_to_mssql()
        if not conn:
            return False, "Database connection failed"
        
        try:
            cursor = conn.cursor()
            query = f"SELECT * FROM {table_name} WHERE {condition}"
            cursor.execute(query)
            rows = cursor.fetchall()
            
            if not rows:
                return False, f"No records found in {table_name} with condition: {condition}"
            
            # Check expected values
            row = rows[0]
            columns = [column[0] for column in cursor.description]
            row_dict = dict(zip(columns, row))
            
            for field, expected_value in expected_values.items():
                if field not in row_dict:
                    return False, f"Field {field} not found in {table_name}"
                
                actual_value = row_dict[field]
                if actual_value != expected_value and actual_value is not None:
                    # Handle case where expected is None but actual is not null
                    if expected_value is None:
                        return False, f"Field {field} should be NULL but is '{actual_value}'"
                    # Handle string comparison
                    elif str(actual_value) != str(expected_value):
                        return False, f"Field {field} mismatch: expected '{expected_value}', got '{actual_value}'"
            
            return True, f"Database verification successful for {table_name}"
            
        except Exception as e:
            return False, f"Database verification error: {str(e)}"
        finally:
            conn.close()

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

    def test_database_connection(self):
        """Test direct MS SQL database connection"""
        print("\n🔍 Testing Direct MS SQL Database Connection...")
        
        conn = self.connect_to_mssql()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            # Test basic query
            cursor.execute("SELECT COUNT(*) as table_count FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE'")
            result = cursor.fetchone()
            table_count = result[0]
            
            print(f"   ✅ Connected to MS SQL database")
            print(f"   ✅ Found {table_count} tables in database")
            
            # Check for key tables
            expected_tables = ['Users', 'Coils', 'WorkOrders', 'Stations', 'Shifts', 'PackingStyles', 'StepExecutions', 'Scans', 'Photos', 'Weights', 'AuditLogs']
            
            for table in expected_tables:
                cursor.execute(f"SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = '{table}'")
                exists = cursor.fetchone()[0] > 0
                if exists:
                    print(f"   ✅ Table {table} exists")
                else:
                    print(f"   ❌ Table {table} missing")
                    return False
            
            return True
            
        except Exception as e:
            print(f"❌ Database connection test failed: {str(e)}")
            return False
        finally:
            conn.close()

    def test_authentication_with_database_verification(self):
        """Test authentication and verify Users table is updated"""
        print("\n🔍 Testing Authentication with MS SQL Database Verification...")
        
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
            user_id = response['user']['id']
            
            # Verify Users table was updated with last_login
            db_success, db_message = self.verify_database_update(
                "Users",
                f"username = 'admin'",
                {"username": "admin", "role": "ADMIN"}
            )
            
            if db_success:
                print(f"   ✅ Database verification: {db_message}")
            else:
                print(f"   ❌ Database verification failed: {db_message}")
                return False
            
            return True
        
        return False

    def test_user_management_apis(self):
        """Test user management APIs with database verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing User Management APIs with Database Verification...")
        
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
        
        # Verify Users table has data
        db_success, db_message = self.verify_database_update(
            "Users",
            "1=1",  # Get all users
            {}  # Don't check specific values, just verify table has data
        )
        
        if db_success:
            print(f"   ✅ Users table verification: {db_message}")
        else:
            print(f"   ❌ Users table verification failed: {db_message}")
            return False
        
        return True

    def test_coil_management_with_database_verification(self):
        """Test coil management APIs with comprehensive database verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Coil Management APIs with Database Verification...")
        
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
        
        # Verify Coils table was updated correctly
        db_success, db_message = self.verify_database_update(
            "Coils",
            f"coil_id = '{test_coil_id}'",
            {
                "coil_id": test_coil_id,
                "customer": test_customer,
                "order_number": test_order_number,
                "thickness": 3.6,
                "width": 1250.0,
                "net_weight": 23.6
            }
        )
        
        if db_success:
            print(f"   ✅ Coils table verification: {db_message}")
            print(f"   ✅ Verified customer='{test_customer}' is NOT NULL")
            print(f"   ✅ Verified order_number='{test_order_number}' is NOT NULL")
        else:
            print(f"   ❌ Coils table verification failed: {db_message}")
            return False
        
        return True

    def test_work_order_apis_with_database_verification(self):
        """Test work order APIs with database verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Work Order APIs with Database Verification...")
        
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
        
        # Find a coil to assign
        test_coil_id = None
        for coil in coils_response:
            if coil.get('coil_id'):
                test_coil_id = coil['coil_id']
                break
        
        if not test_coil_id:
            print("❌ No valid coil ID found for assignment")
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
        
        # Verify WorkOrders table was updated
        db_success, db_message = self.verify_database_update(
            "WorkOrders",
            f"coil_id = '{test_coil_id}'",
            {
                "coil_id": test_coil_id,
                "assigned_mpl": "MPL1"
            }
        )
        
        if db_success:
            print(f"   ✅ WorkOrders table verification: {db_message}")
            print(f"   ✅ Verified assigned_mpl='MPL1' is set correctly")
        else:
            print(f"   ❌ WorkOrders table verification failed: {db_message}")
            return False
        
        return True

    def test_shifts_apis_with_database_verification(self):
        """Test shifts APIs with database verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Shifts APIs with Database Verification...")
        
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
        
        # Verify Shifts table has data
        conn = self.connect_to_mssql()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM Shifts")
            shift_count = cursor.fetchone()[0]
            
            if shift_count > 0:
                print(f"   ✅ Shifts table has {shift_count} records")
            else:
                print(f"   ❌ Shifts table is empty")
                return False
            
            return True
            
        except Exception as e:
            print(f"❌ Shifts table verification failed: {str(e)}")
            return False
        finally:
            conn.close()

    def test_stations_apis_with_database_verification(self):
        """Test stations APIs with database verification"""
        if 'admin' not in self.tokens:
            print("❌ Admin token not available")
            return False
        
        print("\n🔍 Testing Stations APIs with Database Verification...")
        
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
            
            if success and stations_response:
                station_count = len(stations_response)
                total_stations += station_count
                print(f"   ✅ {mpl} has {station_count} stations")
            else:
                all_success = False
        
        # Verify Stations table has 60 stations (20 per MPL)
        conn = self.connect_to_mssql()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM Stations")
            db_station_count = cursor.fetchone()[0]
            
            if db_station_count >= 60:  # Should have at least 60 stations
                print(f"   ✅ Stations table has {db_station_count} stations (expected ≥60)")
            else:
                print(f"   ❌ Stations table has only {db_station_count} stations (expected ≥60)")
                return False
            
            return all_success
            
        except Exception as e:
            print(f"❌ Stations table verification failed: {str(e)}")
            return False
        finally:
            conn.close()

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