import { useState, useEffect, useContext } from 'react';
import { Link } from 'react-router-dom';
import { AuthContext, API } from '../App';
import axios from 'axios';
import { toast } from 'sonner';
import { LayoutDashboard, Package, BarChart3, FileText, Plus, RefreshCw } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Checkbox } from '../components/ui/checkbox';

function WorkOrders() {
  const { user, logout } = useContext(AuthContext);
  const [workOrders, setWorkOrders] = useState([]);
  const [coils, setCoils] = useState([]);
  const [selectedCoils, setSelectedCoils] = useState([]);
  const [loading, setLoading] = useState(false);
  const [showAssignModal, setShowAssignModal] = useState(false);
  const [selectedMPL, setSelectedMPL] = useState('MPL1');

  useEffect(() => {
    fetchWorkOrders();
    fetchCoils();
  }, []);

  const fetchWorkOrders = async () => {
    try {
      const response = await axios.get(`${API}/work-orders`);
      setWorkOrders(response.data);
    } catch (error) {
      console.error('Failed to fetch work orders', error);
    }
  };

  const fetchCoils = async () => {
    try {
      const response = await axios.get(`${API}/coils`);
      setCoils(response.data);
    } catch (error) {
      console.error('Failed to fetch coils', error);
    }
  };

  const importMES = async () => {
    setLoading(true);
    try {
      const response = await axios.post(`${API}/coils/import-mes`);
      toast.success(response.data.message);
      fetchCoils();
    } catch (error) {
      toast.error('Failed to import MES coils');
    } finally {
      setLoading(false);
    }
  };

  const assignCoils = async () => {
    if (selectedCoils.length === 0) {
      toast.error('Please select at least one coil');
      return;
    }

    setLoading(true);
    try {
      const response = await axios.post(`${API}/work-orders/assign`, {
        coil_ids: selectedCoils,
        mpl: selectedMPL
      });
      toast.success(response.data.message);
      setSelectedCoils([]);
      setShowAssignModal(false);
      fetchWorkOrders();
      fetchCoils();
    } catch (error) {
      toast.error('Failed to assign coils');
    } finally {
      setLoading(false);
    }
  };

  const unassignWorkOrder = async (workOrderId) => {
    try {
      await axios.post(`${API}/work-orders/unassign/${workOrderId}`);
      toast.success('Work order unassigned');
      fetchWorkOrders();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to unassign');
    }
  };

  const getStatusBadge = (status) => {
    const badges = {
      NOT_STARTED: 'badge badge-info',
      IN_PROGRESS: 'badge badge-warning',
      PAUSED: 'badge badge-warning',
      COMPLETED: 'badge badge-success',
      ABORTED: 'badge badge-danger'
    };
    return badges[status] || 'badge';
  };

  const availableCoils = coils.filter(coil => 
    !workOrders.some(wo => wo.coil_id === coil.coil_id && wo.packing_status !== 'COMPLETED' && wo.packing_status !== 'ABORTED')
  );

  return (
    <div className="page-container" data-testid="work-orders-page">
      <div className="sidebar">
        <div className="sidebar-header">
          <div className="sidebar-logo">MPL System</div>
        </div>
        <nav className="sidebar-nav">
          <Link to="/" className="nav-item" data-testid="nav-dashboard">
            <LayoutDashboard size={20} />
            Dashboard
          </Link>
          <Link to="/work-orders" className="nav-item active" data-testid="nav-work-orders">
            <Package size={20} />
            Work Orders
          </Link>
          {(user?.role === 'MANAGER' || user?.role === 'ADMIN') && (
            <Link to="/manager-dashboard" className="nav-item" data-testid="nav-manager-dashboard">
              <BarChart3 size={20} />
              Manager Dashboard
            </Link>
          )}
          <Link to="/reports" className="nav-item" data-testid="nav-reports">
            <FileText size={20} />
            Reports
          </Link>
        </nav>
        <div className="sidebar-footer">
          <div className="user-info">
            <div className="user-avatar">{user?.full_name?.charAt(0) || 'U'}</div>
            <div className="user-details">
              <h4>{user?.full_name}</h4>
              <p>{user?.role}</p>
            </div>
          </div>
          <button onClick={logout} className="logout-btn" data-testid="logout-btn">Logout</button>
        </div>
      </div>
      <div className="main-content">
        <div className="content-header">
          <h1>Work Orders</h1>
          <div style={{ display: 'flex', gap: '0.75rem' }}>
            <Button onClick={importMES} disabled={loading} data-testid="import-mes-btn">
              <RefreshCw size={16} />
              Import MES
            </Button>
            <Button onClick={() => setShowAssignModal(true)} data-testid="assign-coils-btn">
              <Plus size={16} />
              Assign Coils
            </Button>
          </div>
        </div>
        <div className="content-body">
          <div className="table-container">
            <table>
              <thead>
                <tr>
                  <th>Coil ID</th>
                  <th>MPL</th>
                  <th>Station</th>
                  <th>Status</th>
                  <th>Step</th>
                  <th>Packing Style</th>
                  <th>Thickness</th>
                  <th>Width</th>
                  <th>Weight</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {workOrders.map((wo) => (
                  <tr key={wo.id} data-testid={`work-order-row-${wo.coil_id}`}>
                    <td><strong>{wo.coil_id}</strong></td>
                    <td><span className="badge badge-primary">{wo.assigned_mpl}</span></td>
                    <td>{wo.assigned_station || '-'}</td>
                    <td><span className={getStatusBadge(wo.packing_status)}>{wo.packing_status.replace('_', ' ')}</span></td>
                    <td>{wo.current_step}/27</td>
                    <td>{wo.coil?.packing_style || '-'}</td>
                    <td>{wo.coil?.thickness}mm</td>
                    <td>{wo.coil?.width}mm</td>
                    <td>{wo.coil?.net_weight}t</td>
                    <td>
                      {wo.packing_status === 'NOT_STARTED' && (
                        <button className="btn btn-danger" style={{ padding: '0.375rem 0.75rem', fontSize: '0.75rem' }} onClick={() => unassignWorkOrder(wo.id)} data-testid={`unassign-btn-${wo.coil_id}`}>
                          Unassign
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {showAssignModal && (
        <div className="modal-overlay" onClick={() => setShowAssignModal(false)} data-testid="assign-modal">
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ marginBottom: '1.5rem' }}>Assign Coils to MPL</h2>
            <div style={{ marginBottom: '1.5rem' }}>
              <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 500 }}>Select MPL</label>
              <select 
                value={selectedMPL} 
                onChange={(e) => setSelectedMPL(e.target.value)}
                style={{ width: '100%', padding: '0.5rem', borderRadius: '6px', border: '1px solid #E2E8F0' }}
                data-testid="mpl-select"
              >
                <option value="MPL1">MPL1</option>
                <option value="MPL2">MPL2</option>
                <option value="MPL3">MPL3</option>
              </select>
            </div>
            <div style={{ marginBottom: '1.5rem', maxHeight: '400px', overflowY: 'auto' }}>
              <h3 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Available Coils</h3>
              {availableCoils.map((coil) => (
                <div key={coil.coil_id} style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', padding: '0.75rem', background: '#F8FAFC', borderRadius: '6px', marginBottom: '0.5rem' }}>
                  <Checkbox 
                    checked={selectedCoils.includes(coil.coil_id)}
                    onCheckedChange={(checked) => {
                      if (checked) {
                        setSelectedCoils([...selectedCoils, coil.coil_id]);
                      } else {
                        setSelectedCoils(selectedCoils.filter(id => id !== coil.coil_id));
                      }
                    }}
                    data-testid={`coil-checkbox-${coil.coil_id}`}
                  />
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600 }}>{coil.coil_id}</div>
                    <div style={{ fontSize: '0.75rem', color: '#64748B' }}>
                      {coil.thickness}mm × {coil.width}mm | {coil.net_weight}t | {coil.packing_style}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <div style={{ display: 'flex', gap: '0.75rem', justifyContent: 'flex-end' }}>
              <Button variant="outline" onClick={() => setShowAssignModal(false)} data-testid="cancel-assign-btn">Cancel</Button>
              <Button onClick={assignCoils} disabled={loading || selectedCoils.length === 0} data-testid="confirm-assign-btn">Assign ({selectedCoils.length})</Button>
            </div>
          </div>
        </div>
      )}

      <style jsx>{`
        .modal-overlay {
          position: fixed;
          top: 0;
          left: 0;
          right: 0;
          bottom: 0;
          background: rgba(0, 0, 0, 0.5);
          display: flex;
          align-items: center;
          justify-content: center;
          z-index: 9999;
        }
        .modal-content {
          background: white;
          border-radius: 12px;
          padding: 2rem;
          max-width: 600px;
          width: 90%;
          max-height: 80vh;
          overflow-y: auto;
          z-index: 10000;
        }
      `}</style>
    </div>
  );
}

export default WorkOrders;