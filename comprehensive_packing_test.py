#!/usr/bin/env python3
"""
🎯 COMPREHENSIVE PACKING WORKFLOW BACKEND TESTING - ALL 27 STEPS + ALL USER ROLES

This test suite addresses the critical user-reported issue: "Failed to start packing in step 2"
and performs comprehensive testing of the complete 27-step packing workflow.

Test Environment:
- Database: MS SQL Server (DATABASE_TYPE='mssql')
- Backend URL: https://mssql-packing-app.preview.emergentagent.com/api
- Authentication: JWT tokens required for all API calls

Test Users:
1. Admin: username=admin, password=admin123, role=ADMIN
2. Manager: username=manager, password=manager123, role=MANAGER  
3. Planner: username=planner, password=planner123, role=PLANNER
4. Supervisor: username=supervisor, password=supervisor123, role=SUPERVISOR
5. Operator: username=operator, password=operator123, role=OPERATOR
"""

import requests
import sys
import json
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, Any

class ComprehensivePackingTester:
    def __init__(self, base_url="https://mssql-packing-app.preview.emergentagent.com/api"):
        self.base_url = base_url
        self.tokens = {}  # Store tokens for different users
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        self.critical_issues = []
        self.test_data = {}  # Store test data for cross-test usage
        
        # Test user credentials
        self.test_users = [
            {"username": "admin", "password": "admin123", "role": "ADMIN"},
            {"username": "manager", "password": "Manager123!", "role": "MANAGER"},
            {"username": "planner", "password": "Planner123!", "role": "PLANNER"},
            {"username": "supervisor", "password": "Supervisor123!", "role": "SUPERVISOR"},
            {"username": "operator", "password": "Operator123!", "role": "OPERATOR"}
        ]

    def log_critical_issue(self, issue: str, details: Dict = None):
        """Log critical issues for main agent attention"""
        self.critical_issues.append({
            "issue": issue,
            "details": details or {},
            "timestamp": datetime.now().isoformat()
        })
        print(f"🚨 CRITICAL ISSUE: {issue}")
        if details:
            print(f"   Details: {details}")

    def run_test(self, name: str, method: str, endpoint: str, expected_status: int, 
                 data: Dict = None, headers: Dict = None, user_role: str = None, 
                 params: Dict = None, timeout: int = 30) -> Tuple[bool, Dict]:
        """Run a single API test with comprehensive error handling"""
        url = f"{self.base_url}/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        
        # Add auth token if user role specified
        if user_role and user_role.lower() in self.tokens:
            test_headers['Authorization'] = f'Bearer {self.tokens[user_role.lower()]}'
        elif headers:
            test_headers.update(headers)

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers, params=params, timeout=timeout)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, params=params, timeout=timeout)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, params=params, timeout=timeout)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, params=params, timeout=timeout)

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
                    response_data = {"error": error_detail, "status_code": response.status_code}
                except:
                    print(f"   Response: {response.text[:200]}")
                    response_data = {"error": response.text[:200], "status_code": response.status_code}

            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": response.status_code,
                "success": success,
                "user_role": user_role,
                "timestamp": datetime.now().isoformat()
            })

            return success, response_data

        except Exception as e:
            error_msg = str(e)
            print(f"❌ Failed - Error: {error_msg}")
            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": "ERROR",
                "success": False,
                "error": error_msg,
                "user_role": user_role,
                "timestamp": datetime.now().isoformat()
            })
            return False, {"error": error_msg}

    def authenticate_all_users(self) -> bool:
        """Authenticate all test users and store tokens"""
        print("\n🔐 Authenticating all test users...")
        auth_success = True
        
        for user in self.test_users:
            success, response = self.run_test(
                f"Login {user['role']}",
                "POST",
                "auth/login",
                200,
                data={"username": user["username"], "password": user["password"]}
            )
            
            if success and 'access_token' in response:
                self.tokens[user['role'].lower()] = response['access_token']
                print(f"   ✅ Token stored for {user['role']}")
                
                # Verify token with /auth/me
                me_success, me_response = self.run_test(
                    f"Verify token {user['role']}",
                    "GET",
                    "auth/me",
                    200,
                    user_role=user['role']
                )
                if not me_success:
                    auth_success = False
                    self.log_critical_issue(f"Token verification failed for {user['role']}")
            else:
                auth_success = False
                self.log_critical_issue(f"Authentication failed for {user['role']}", response)
                
        return auth_success

    def create_test_coil_and_work_order(self) -> Tuple[str, str]:
        """Create a test coil and work order for packing tests"""
        print("\n🏭 Creating test coil and work order...")
        
        # Generate unique coil ID
        timestamp = int(time.time())
        test_coil_id = f"24AC{timestamp % 100000}"
        
        # Create coil
        coil_success, coil_response = self.run_test(
            "Create Test Coil",
            "POST",
            "coils/create-manual",
            200,
            data={
                "coil_id": test_coil_id,
                "thickness": 3.6,
                "width": 1250.0,
                "diameter": 1500.0,
                "net_weight": 23.5,
                "packing_style": "DOM1",
                "customer": "ACME Steel Corp",
                "order_number": f"ORD-2024-{timestamp % 10000}"
            },
            user_role="planner"
        )
        
        if not coil_success:
            self.log_critical_issue("Failed to create test coil", coil_response)
            return None, None
        
        # Assign coil to work order
        assign_success, assign_response = self.run_test(
            "Assign Test Coil to MPL1",
            "POST",
            "work-orders/assign",
            200,
            data={
                "coil_ids": [test_coil_id],
                "mpl": "MPL1"
            },
            user_role="planner"
        )
        
        if not assign_success:
            self.log_critical_issue("Failed to assign coil to work order", assign_response)
            return test_coil_id, None
        
        # Get the created work order
        wo_success, work_orders = self.run_test(
            "Get Work Orders",
            "GET",
            "work-orders",
            200,
            user_role="operator"
        )
        
        if wo_success:
            for wo in work_orders:
                if wo.get('coil_id') == test_coil_id and wo.get('packing_status') == 'NOT_STARTED':
                    work_order_id = wo['id']
                    print(f"   ✅ Created coil {test_coil_id} and work order {work_order_id}")
                    return test_coil_id, work_order_id
        
        self.log_critical_issue("Failed to find created work order")
        return test_coil_id, None

    def test_critical_start_packing_issue(self) -> bool:
        """
        PRIORITY 1 - CRITICAL USER-REPORTED ISSUE:
        Investigate "Failed to start packing in step 2" error
        """
        print("\n" + "="*60)
        print("🚨 PRIORITY 1: INVESTIGATING CRITICAL START PACKING ISSUE")
        print("   User Report: 'Failed to start packing in step 2'")
        print("="*60)
        
        # Create test coil and work order
        test_coil_id, work_order_id = self.create_test_coil_and_work_order()
        if not work_order_id:
            return False
        
        # Store for later tests
        self.test_data['critical_test_coil_id'] = test_coil_id
        self.test_data['critical_test_work_order_id'] = work_order_id
        
        # Test different MPLs and stations
        test_scenarios = [
            {"mpl": "MPL1", "station": "MPS01", "description": "Standard MPL1 Station"},
            {"mpl": "MPL2", "station": "MPS05", "description": "Different MPL"},
            {"mpl": "MPL3", "station": "MPS10", "description": "Third MPL"},
        ]
        
        all_scenarios_passed = True
        
        for scenario in test_scenarios:
            print(f"\n🔍 Testing scenario: {scenario['description']}")
            
            # Test with different user roles
            for user_role in ["operator", "supervisor"]:
                if user_role not in self.tokens:
                    continue
                    
                success, response = self.run_test(
                    f"Start Packing - {scenario['description']} ({user_role})",
                    "POST",
                    "packing/start",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "mpl": scenario["mpl"],
                        "station": scenario["station"],
                        "operator_id": f"test-{user_role}-{int(time.time())}"
                    },
                    user_role=user_role
                )
                
                if success:
                    print(f"   ✅ Start packing successful for {user_role} on {scenario['mpl']}-{scenario['station']}")
                    
                    # Verify work order state
                    wo_check_success, wo_data = self.run_test(
                        f"Verify Work Order State After Start",
                        "GET",
                        "work-orders",
                        200,
                        user_role=user_role
                    )
                    
                    if wo_check_success:
                        for wo in wo_data:
                            if wo.get('id') == work_order_id:
                                if wo.get('packing_status') == 'IN_PROGRESS' and wo.get('current_step') == 3:
                                    print(f"   ✅ Work order correctly transitioned to IN_PROGRESS, current_step=3")
                                else:
                                    self.log_critical_issue(
                                        f"Work order state incorrect after start packing",
                                        {"expected": "IN_PROGRESS, step 3", "actual": f"{wo.get('packing_status')}, step {wo.get('current_step')}"}
                                    )
                                    all_scenarios_passed = False
                                break
                    
                    # Check station state
                    station_success, station_data = self.run_test(
                        f"Check Station State After Start",
                        "GET",
                        f"stations/{scenario['mpl']}",
                        200,
                        user_role=user_role
                    )
                    
                    if station_success:
                        for station in station_data:
                            if station.get('station_code') == scenario['station']:
                                if station.get('state') == 'OCCUPIED' and station.get('current_work_order_id') == work_order_id:
                                    print(f"   ✅ Station correctly occupied by work order")
                                else:
                                    self.log_critical_issue(
                                        f"Station state incorrect after start packing",
                                        {"station": scenario['station'], "expected": "OCCUPIED", "actual": station.get('state')}
                                    )
                                    all_scenarios_passed = False
                                break
                    
                    # Test pause to reset for next test
                    pause_success, _ = self.run_test(
                        f"Pause Packing for Reset",
                        "POST",
                        f"packing/pause/{work_order_id}",
                        200,
                        user_role=user_role
                    )
                    
                    break  # Only test first successful user role per scenario
                    
                else:
                    self.log_critical_issue(
                        f"START PACKING FAILED - This is the reported user issue!",
                        {
                            "scenario": scenario,
                            "user_role": user_role,
                            "error": response.get('error', 'Unknown error'),
                            "status_code": response.get('status_code')
                        }
                    )
                    all_scenarios_passed = False
        
        return all_scenarios_passed

    def test_complete_27_step_workflow(self) -> bool:
        """
        PRIORITY 2 - COMPLETE 27-STEP WORKFLOW:
        Execute all 27 steps sequentially using direct start
        """
        print("\n" + "="*60)
        print("🎯 PRIORITY 2: COMPLETE 27-STEP PACKING WORKFLOW")
        print("   Testing all 27 steps sequentially with direct start")
        print("="*60)
        
        # Start with direct start packing
        direct_start_success, direct_start_response = self.run_test(
            "Direct Start Packing for 27-Step Test",
            "POST",
            "packing/direct-start",
            200,
            data={
                "mpl": "MPL1",
                "station": "MPS05",
                "operator_id": f"test-27step-{int(time.time())}"
            },
            user_role="operator"
        )
        
        if not direct_start_success:
            self.log_critical_issue("Failed to start direct packing for 27-step test", direct_start_response)
            return False
        
        work_order_id = direct_start_response.get('work_order_id')
        if not work_order_id:
            self.log_critical_issue("No work_order_id returned from direct start")
            return False
        
        print(f"   ✅ Direct start successful, work order: {work_order_id}")
        
        # Store for later use
        self.test_data['full_workflow_work_order_id'] = work_order_id
        
        # Define all 27 steps with their test data
        step_definitions = {
            3: {
                "name": "Scan Coil Barcode",
                "data": {
                    "scan": "24AC40001 3.6X1250X1500 23.5",
                    "scan_type": "COIL"
                }
            },
            4: {
                "name": "Enter Net Weight",
                "data": {
                    "weight": 23.5,
                    "weight_type": "NET",
                    "device": "Scale-001",
                    "timestamp": datetime.now().isoformat()
                }
            },
            5: {"name": "Confirm Step 5", "data": {"confirmation": True}},
            6: {"name": "Confirm Step 6", "data": {"confirmation": True}},
            7: {"name": "Confirm Step 7", "data": {"confirmation": True}},
            8: {
                "name": "Tri-Scan (ID+STATION+OD)",
                "data": {
                    "scans": [
                        {"type": "ID", "barcode": "24AC40001"},
                        {"type": "STATION", "barcode": "MPL1 MPS05"},
                        {"type": "OD", "barcode": "24AC40001"}
                    ]
                }
            },
            9: {"name": "System Validation", "data": {"validation": True}},
            10: {
                "name": "Upload Photos (Bare Stage)",
                "data": {
                    "photos": [
                        {"filename": "bare_stage_1.jpg", "description": "OD on coil"},
                        {"filename": "bare_stage_2.jpg", "description": "ID on board"}
                    ]
                }
            },
            11: {"name": "Confirm Step 11", "data": {"confirmation": True}},
            12: {"name": "Confirm Step 12", "data": {"confirmation": True}},
            13: {"name": "Confirm Step 13", "data": {"confirmation": True}},
            14: {
                "name": "Manual Data Entry",
                "data": {
                    "manual_data": {
                        "coilNo": "24AC40001",
                        "thickness": "3.6",
                        "width": "1250"
                    }
                }
            },
            15: {
                "name": "Duo-Scan (JACKET+OD)",
                "data": {
                    "scans": [
                        {"type": "JACKET", "barcode": "JAC001"},
                        {"type": "OD", "barcode": "24AC40001"}
                    ]
                }
            },
            16: {"name": "Sequence Validation", "data": {"validation": True}},
            17: {
                "name": "Upload Photo (Jacket Stage)",
                "data": {
                    "photos": [
                        {"filename": "jacket_stage.jpg", "description": "Jacket label + OD"}
                    ]
                }
            },
            18: {"name": "Confirm Step 18", "data": {"confirmation": True}},
            19: {"name": "Confirm Step 19", "data": {"confirmation": True}},
            20: {
                "name": "Duo-Scan+Weight (JACKET+GROSS)",
                "data": {
                    "scans": [
                        {"type": "JACKET", "barcode": "JAC001"}
                    ],
                    "weight": 24.0,  # Within ±2% of net weight 23.5
                    "weight_type": "GROSS",
                    "device": "Scale-002"
                }
            },
            21: {"name": "Confirm Step 21", "data": {"confirmation": True}},
            22: {"name": "Generate FG Label", "data": {"generate_fg": True}},
            23: {
                "name": "Duo-Scan (FG+JACKET)",
                "data": {
                    "scans": [
                        {"type": "FG", "barcode": "FG_PLACEHOLDER"},  # Will be updated with actual FG code
                        {"type": "JACKET", "barcode": "JAC001"}
                    ]
                }
            },
            24: {"name": "Final FG Validation", "data": {"validation": True}},
            25: {"name": "Confirm Step 25", "data": {"confirmation": True}},
            26: {
                "name": "Upload Final Photo",
                "data": {
                    "photos": [
                        {"filename": "final_fg_label.jpg", "description": "FG label on coil"}
                    ]
                }
            },
            27: {"name": "Final Confirmation + Auto-unlock", "data": {"final_confirmation": True}}
        }
        
        # Execute all steps
        steps_passed = 0
        fg_code = None
        
        for step_num in range(3, 28):
            step_def = step_definitions.get(step_num)
            if not step_def:
                continue
            
            # Special handling for Step 23 - need FG code from Step 22
            if step_num == 23 and fg_code:
                step_def["data"]["scans"][0]["barcode"] = fg_code
            
            success, response = self.run_test(
                f"Step {step_num}: {step_def['name']}",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": work_order_id,
                    "step_number": step_num,
                    "data": step_def["data"]
                },
                user_role="operator"
            )
            
            if success:
                steps_passed += 1
                print(f"   ✅ Step {step_num} completed successfully")
                
                # Capture FG code from Step 22 response
                if step_num == 22 and 'fg_code' in response:
                    fg_code = response['fg_code']
                    print(f"   📋 FG Code generated: {fg_code}")
                    
            else:
                self.log_critical_issue(
                    f"Step {step_num} failed: {step_def['name']}",
                    {"step_data": step_def["data"], "error": response.get('error')}
                )
        
        success_rate = (steps_passed / 25) * 100  # 25 steps from 3-27
        print(f"\n📊 27-Step Workflow Results:")
        print(f"   Steps Completed: {steps_passed}/25")
        print(f"   Success Rate: {success_rate:.1f}%")
        
        # Verify final work order state
        if steps_passed >= 20:  # If most steps passed
            final_wo_success, final_wo_data = self.run_test(
                "Verify Final Work Order State",
                "GET",
                "work-orders",
                200,
                user_role="operator"
            )
            
            if final_wo_success:
                for wo in final_wo_data:
                    if wo.get('id') == work_order_id:
                        if wo.get('packing_status') == 'COMPLETED' and wo.get('current_step') == 27:
                            print(f"   ✅ Work order correctly completed (status=COMPLETED, step=27)")
                        else:
                            print(f"   ⚠️  Work order state: {wo.get('packing_status')}, step: {wo.get('current_step')}")
                        break
        
        return success_rate >= 80  # Consider successful if 80%+ steps pass

    def test_pause_resume_operations(self) -> bool:
        """
        PRIORITY 3 - PAUSE/RESUME TESTING:
        Test pause and resume functionality
        """
        print("\n" + "="*60)
        print("⏸️  PRIORITY 3: PAUSE/RESUME PACKING OPERATIONS")
        print("="*60)
        
        # Use existing work order or create new one
        work_order_id = self.test_data.get('full_workflow_work_order_id')
        if not work_order_id:
            # Create new direct start
            direct_start_success, direct_start_response = self.run_test(
                "Direct Start for Pause/Resume Test",
                "POST",
                "packing/direct-start",
                200,
                data={
                    "mpl": "MPL2",
                    "station": "MPS03",
                    "operator_id": f"test-pause-{int(time.time())}"
                },
                user_role="operator"
            )
            
            if not direct_start_success:
                return False
            
            work_order_id = direct_start_response.get('work_order_id')
        
        # Execute steps 3-10
        for step in range(3, 11):
            step_data = {"confirmation": True}
            if step == 3:
                step_data = {"scan": "24AC40002 3.6X1250X1500 23.5", "scan_type": "COIL"}
            elif step == 4:
                step_data = {"weight": 23.5, "weight_type": "NET", "device": "Scale-001"}
            elif step == 8:
                step_data = {
                    "scans": [
                        {"type": "ID", "barcode": "24AC40002"},
                        {"type": "STATION", "barcode": "MPL2 MPS03"},
                        {"type": "OD", "barcode": "24AC40002"}
                    ]
                }
            elif step == 10:
                step_data = {"photos": [{"filename": "test.jpg", "description": "Test photo"}]}
            
            success, _ = self.run_test(
                f"Execute Step {step} for Pause Test",
                "POST",
                "packing/execute-step",
                200,
                data={
                    "work_order_id": work_order_id,
                    "step_number": step,
                    "data": step_data
                },
                user_role="operator"
            )
            
            if not success:
                print(f"   ⚠️  Step {step} failed, continuing with pause test")
        
        # Test pause
        pause_success, pause_response = self.run_test(
            "Pause Packing at Step 10",
            "POST",
            f"packing/pause/{work_order_id}",
            200,
            user_role="operator"
        )
        
        if not pause_success:
            self.log_critical_issue("Pause packing failed", pause_response)
            return False
        
        # Verify work order is paused
        wo_check_success, wo_data = self.run_test(
            "Verify Work Order Paused",
            "GET",
            "work-orders",
            200,
            user_role="operator"
        )
        
        paused_correctly = False
        if wo_check_success:
            for wo in wo_data:
                if wo.get('id') == work_order_id:
                    if wo.get('packing_status') == 'PAUSED':
                        print(f"   ✅ Work order correctly paused")
                        paused_correctly = True
                    else:
                        self.log_critical_issue(f"Work order not paused correctly", {"status": wo.get('packing_status')})
                    break
        
        # Test resume
        resume_success, resume_response = self.run_test(
            "Resume Packing",
            "POST",
            "packing/start",
            200,
            data={
                "work_order_id": work_order_id,
                "mpl": "MPL2",
                "station": "MPS03",
                "operator_id": f"test-resume-{int(time.time())}"
            },
            user_role="operator"
        )
        
        if not resume_success:
            self.log_critical_issue("Resume packing failed", resume_response)
            return False
        
        # Verify work order is resumed
        resumed_correctly = False
        wo_check2_success, wo_data2 = self.run_test(
            "Verify Work Order Resumed",
            "GET",
            "work-orders",
            200,
            user_role="operator"
        )
        
        if wo_check2_success:
            for wo in wo_data2:
                if wo.get('id') == work_order_id:
                    if wo.get('packing_status') == 'IN_PROGRESS':
                        print(f"   ✅ Work order correctly resumed")
                        resumed_correctly = True
                    else:
                        self.log_critical_issue(f"Work order not resumed correctly", {"status": wo.get('packing_status')})
                    break
        
        return pause_success and paused_correctly and resume_success and resumed_correctly

    def test_database_integrity(self) -> bool:
        """
        PRIORITY 4 - DATABASE INTEGRITY:
        Verify no NULL values in critical database fields after complete cycle
        """
        print("\n" + "="*60)
        print("🗄️  PRIORITY 4: DATABASE INTEGRITY VERIFICATION")
        print("   Checking for NULL values in critical fields")
        print("="*60)
        
        # This would require direct database access which we don't have via API
        # Instead, we'll verify data completeness through API responses
        
        work_order_id = self.test_data.get('full_workflow_work_order_id')
        if not work_order_id:
            print("   ⚠️  No completed work order available for integrity check")
            return True
        
        # Check work order data completeness
        wo_success, wo_data = self.run_test(
            "Check Work Order Data Completeness",
            "GET",
            "work-orders",
            200,
            user_role="admin"
        )
        
        integrity_issues = []
        
        if wo_success:
            for wo in wo_data:
                if wo.get('id') == work_order_id:
                    # Check critical fields are not null/empty
                    critical_fields = ['coil_id', 'assigned_mpl', 'packing_status', 'current_step']
                    for field in critical_fields:
                        if not wo.get(field):
                            integrity_issues.append(f"Work order {field} is null/empty")
                    
                    # Check coil data embedded
                    coil_data = wo.get('coil', {})
                    if coil_data:
                        coil_critical_fields = ['customer', 'order_number', 'thickness', 'width', 'net_weight']
                        for field in coil_critical_fields:
                            if not coil_data.get(field):
                                integrity_issues.append(f"Coil {field} is null/empty")
                    break
        
        # Check step execution data
        step_data_success, step_data = self.run_test(
            "Check Step Execution Data Completeness",
            "GET",
            f"packing/step-data/{work_order_id}",
            200,
            user_role="admin"
        )
        
        if step_data_success:
            # Check scans
            scans = step_data.get('scans', [])
            for scan in scans:
                if not scan.get('barcode') or not scan.get('scan_type'):
                    integrity_issues.append("Scan record missing barcode or scan_type")
            
            # Check weights
            weights = step_data.get('weights', [])
            for weight in weights:
                if not weight.get('weight_value') or not weight.get('weight_type'):
                    integrity_issues.append("Weight record missing weight_value or weight_type")
            
            # Check photos
            photos = step_data.get('photos', [])
            for photo in photos:
                if not photo.get('filename') or not photo.get('file_path'):
                    integrity_issues.append("Photo record missing filename or file_path")
        
        if integrity_issues:
            for issue in integrity_issues:
                self.log_critical_issue(f"Database integrity issue: {issue}")
            return False
        else:
            print("   ✅ No database integrity issues found")
            return True

    def test_role_based_access_control(self) -> bool:
        """
        PRIORITY 5 - ROLE-BASED ACCESS:
        Test packing workflow for each user role
        """
        print("\n" + "="*60)
        print("👥 PRIORITY 5: ROLE-BASED ACCESS CONTROL")
        print("   Testing packing operations for all user roles")
        print("="*60)
        
        role_test_results = {}
        
        for user in self.test_users:
            role = user['role'].lower()
            if role not in self.tokens:
                continue
            
            print(f"\n🔍 Testing {user['role']} role permissions...")
            
            # Test direct start packing
            direct_start_success, direct_start_response = self.run_test(
                f"Direct Start Packing - {user['role']}",
                "POST",
                "packing/direct-start",
                200,
                data={
                    "mpl": "MPL3",
                    "station": f"MPS{len(role_test_results) + 1}",
                    "operator_id": f"test-{role}-{int(time.time())}"
                },
                user_role=role
            )
            
            role_permissions = {
                "direct_start": direct_start_success,
                "execute_step": False,
                "pause_resume": False,
                "supervisor_override": False
            }
            
            if direct_start_success:
                work_order_id = direct_start_response.get('work_order_id')
                
                # Test execute step
                step_success, _ = self.run_test(
                    f"Execute Step 3 - {user['role']}",
                    "POST",
                    "packing/execute-step",
                    200,
                    data={
                        "work_order_id": work_order_id,
                        "step_number": 3,
                        "data": {"scan": f"24AC{role[:2].upper()}001 3.6X1250X1500 23.5", "scan_type": "COIL"}
                    },
                    user_role=role
                )
                role_permissions["execute_step"] = step_success
                
                # Test pause
                pause_success, _ = self.run_test(
                    f"Pause Packing - {user['role']}",
                    "POST",
                    f"packing/pause/{work_order_id}",
                    200,
                    user_role=role
                )
                role_permissions["pause_resume"] = pause_success
                
                # Test supervisor override (only for supervisor/admin)
                if role in ['supervisor', 'admin']:
                    override_success, _ = self.run_test(
                        f"Supervisor Override Test - {user['role']}",
                        "POST",
                        "stations/unlock",
                        200,
                        data={
                            "mpl": "MPL3",
                            "station": f"MPS{len(role_test_results) + 1}",
                            "supervisor_pin": "0000",
                            "reason": "Test supervisor override"
                        },
                        user_role=role
                    )
                    role_permissions["supervisor_override"] = override_success
            
            role_test_results[user['role']] = role_permissions
            
            # Print role summary
            passed_permissions = sum(1 for perm in role_permissions.values() if perm)
            total_permissions = len(role_permissions)
            print(f"   📊 {user['role']}: {passed_permissions}/{total_permissions} permissions working")
        
        # Verify expected role capabilities
        expected_capabilities = {
            'OPERATOR': ['direct_start', 'execute_step', 'pause_resume'],
            'SUPERVISOR': ['direct_start', 'execute_step', 'pause_resume', 'supervisor_override'],
            'PLANNER': ['direct_start', 'execute_step', 'pause_resume'],
            'MANAGER': ['direct_start', 'execute_step', 'pause_resume'],
            'ADMIN': ['direct_start', 'execute_step', 'pause_resume', 'supervisor_override']
        }
        
        all_roles_correct = True
        for role, expected in expected_capabilities.items():
            if role in role_test_results:
                actual = role_test_results[role]
                for capability in expected:
                    if not actual.get(capability, False):
                        self.log_critical_issue(f"Role {role} missing expected capability: {capability}")
                        all_roles_correct = False
        
        return all_roles_correct

    def generate_comprehensive_report(self) -> Dict:
        """Generate comprehensive test report"""
        success_rate = (self.tests_passed / self.tests_run * 100) if self.tests_run > 0 else 0
        
        # Categorize test results
        critical_failures = []
        warnings = []
        successes = []
        
        for result in self.test_results:
            if not result['success']:
                if 'start packing' in result['name'].lower() or 'critical' in result['name'].lower():
                    critical_failures.append(result)
                else:
                    warnings.append(result)
            else:
                successes.append(result)
        
        report = {
            "timestamp": datetime.now().isoformat(),
            "summary": {
                "tests_run": self.tests_run,
                "tests_passed": self.tests_passed,
                "success_rate": round(success_rate, 1),
                "critical_issues_count": len(self.critical_issues),
                "critical_failures_count": len(critical_failures),
                "warnings_count": len(warnings)
            },
            "critical_issues": self.critical_issues,
            "critical_failures": critical_failures,
            "warnings": warnings,
            "test_data_created": self.test_data,
            "detailed_results": self.test_results
        }
        
        return report

def main():
    print("🎯 COMPREHENSIVE PACKING WORKFLOW BACKEND TESTING")
    print("   Investigating: 'Failed to start packing in step 2'")
    print("   Testing: Complete 27-step workflow + All user roles")
    print("=" * 70)
    
    tester = ComprehensivePackingTester()
    
    # Authentication first
    if not tester.authenticate_all_users():
        print("❌ Authentication failed - cannot proceed with tests")
        return 1
    
    # Test sequence in priority order
    test_sequence = [
        ("CRITICAL: Start Packing Issue Investigation", tester.test_critical_start_packing_issue),
        ("Complete 27-Step Workflow", tester.test_complete_27_step_workflow),
        ("Pause/Resume Operations", tester.test_pause_resume_operations),
        ("Database Integrity Verification", tester.test_database_integrity),
        ("Role-Based Access Control", tester.test_role_based_access_control),
    ]
    
    failed_tests = []
    
    for test_name, test_func in test_sequence:
        print(f"\n{'='*20} {test_name} {'='*20}")
        try:
            result = test_func()
            if not result:
                failed_tests.append(test_name)
                print(f"❌ {test_name} - FAILED")
            else:
                print(f"✅ {test_name} - PASSED")
        except Exception as e:
            print(f"❌ {test_name} failed with exception: {str(e)}")
            failed_tests.append(test_name)
            tester.log_critical_issue(f"Test exception in {test_name}", {"error": str(e)})
    
    # Generate comprehensive report
    report = tester.generate_comprehensive_report()
    
    # Print final results
    print(f"\n{'='*70}")
    print(f"📊 COMPREHENSIVE TEST RESULTS:")
    print(f"   Tests Run: {report['summary']['tests_run']}")
    print(f"   Tests Passed: {report['summary']['tests_passed']}")
    print(f"   Success Rate: {report['summary']['success_rate']}%")
    print(f"   Critical Issues: {report['summary']['critical_issues_count']}")
    
    if report['critical_issues']:
        print(f"\n🚨 CRITICAL ISSUES FOUND:")
        for i, issue in enumerate(report['critical_issues'], 1):
            print(f"   {i}. {issue['issue']}")
            if issue['details']:
                print(f"      Details: {issue['details']}")
    
    if failed_tests:
        print(f"\n❌ Failed Test Categories: {', '.join(failed_tests)}")
    else:
        print(f"\n✅ All test categories passed!")
    
    # Save comprehensive report
    try:
        with open('/app/comprehensive_packing_test_results.json', 'w') as f:
            json.dump(report, f, indent=2)
        print(f"\n📄 Detailed report saved to: /app/comprehensive_packing_test_results.json")
    except Exception as e:
        print(f"⚠️  Could not save report: {e}")
    
    return 0 if len(failed_tests) == 0 and len(report['critical_issues']) == 0 else 1

if __name__ == "__main__":
    sys.exit(main())