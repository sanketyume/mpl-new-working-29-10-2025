import { useState, useContext } from 'react';
import { Link } from 'react-router-dom';
import { AuthContext, API } from '../App';
import axios from 'axios';
import { toast } from 'sonner';
import { LayoutDashboard, Package, BarChart3, FileText, Download, Search, FileDown } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';

function Reports() {
  const { user, logout } = useContext(AuthContext);
  const [coilId, setCoilId] = useState('');
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);

  const fetchCoilReport = async () => {
    if (!coilId) {
      toast.error('Please enter a Coil ID');
      return;
    }

    setLoading(true);
    try {
      const response = await axios.get(`${API}/reports/coil/${coilId}`);
      setReport(response.data);
      toast.success('Report generated');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to generate report');
      setReport(null);
    } finally {
      setLoading(false);
    }
  };

  const exportReport = () => {
    if (!report) return;
    
    const dataStr = JSON.stringify(report, null, 2);
    const dataBlob = new Blob([dataStr], { type: 'application/json' });
    const url = URL.createObjectURL(dataBlob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `coil_report_${coilId}.json`;
    link.click();
    toast.success('Report exported');
  };

  return (
    <div className="page-container" data-testid="reports-page">
      <div className="sidebar">
        <div className="sidebar-header">
          <div className="sidebar-logo">MPL System</div>
        </div>
        <nav className="sidebar-nav">
          <Link to="/" className="nav-item" data-testid="nav-dashboard">
            <LayoutDashboard size={20} />
            Dashboard
          </Link>
          {(user?.role === 'PLANNER' || user?.role === 'ADMIN' || user?.role === 'SUPERVISOR') && (
            <Link to="/work-orders" className="nav-item" data-testid="nav-work-orders">
              <Package size={20} />
              Work Orders
            </Link>
          )}
          {(user?.role === 'MANAGER' || user?.role === 'ADMIN') && (
            <Link to="/manager-dashboard" className="nav-item" data-testid="nav-manager-dashboard">
              <BarChart3 size={20} />
              Manager Dashboard
            </Link>
          )}
          <Link to="/reports" className="nav-item active" data-testid="nav-reports">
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
          <h1>Reports</h1>
        </div>
        <div className="content-body">
          <div className="card" style={{ marginBottom: '2rem' }}>
            <h2 style={{ marginBottom: '1.5rem', fontSize: '1.25rem', fontWeight: 600 }}>Coil Report</h2>
            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'flex-end' }}>
              <div style={{ flex: 1 }}>
                <Label htmlFor="coil-id-input">Coil ID</Label>
                <Input
                  id="coil-id-input"
                  placeholder="Enter Coil ID (e.g., 24AC40002)"
                  value={coilId}
                  onChange={(e) => setCoilId(e.target.value)}
                  onKeyPress={(e) => e.key === 'Enter' && fetchCoilReport()}
                  data-testid="coil-id-input"
                />
              </div>
              <Button onClick={fetchCoilReport} disabled={loading} data-testid="generate-report-btn">
                <Search size={16} />
                Generate Report
              </Button>
            </div>
          </div>

          {report && (
            <div className="card" data-testid="report-results">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
                <h2 style={{ fontSize: '1.25rem', fontWeight: 600 }}>Report: {report.coil.coil_id}</h2>
                <Button onClick={exportReport} variant="outline" data-testid="export-report-btn">
                  <FileDown size={16} />
                  Export JSON
                </Button>
              </div>

              <div className="report-section" style={{ marginBottom: '2rem' }}>
                <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1rem', color: '#4A90E2' }}>Coil Information</h3>
                <div className="info-grid">
                  <div className="info-item">
                    <div className="info-label">Coil ID</div>
                    <div className="info-value">{report.coil.coil_id}</div>
                  </div>
                  <div className="info-item">
                    <div className="info-label">Packing Style</div>
                    <div className="info-value">{report.coil.packing_style}</div>
                  </div>
                  <div className="info-item">
                    <div className="info-label">Thickness</div>
                    <div className="info-value">{report.coil.thickness}mm</div>
                  </div>
                  <div className="info-item">
                    <div className="info-label">Width</div>
                    <div className="info-value">{report.coil.width}mm</div>
                  </div>
                  <div className="info-item">
                    <div className="info-label">Diameter</div>
                    <div className="info-value">{report.coil.diameter}mm</div>
                  </div>
                  <div className="info-item">
                    <div className="info-label">Net Weight</div>
                    <div className="info-value">{report.coil.net_weight}t</div>
                  </div>
                  <div className="info-item">
                    <div className="info-label">MES Status</div>
                    <div className="info-value"><span className="badge badge-primary">{report.coil.mes_status}</span></div>
                  </div>
                </div>
              </div>

              <div className="report-section">
                <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '1rem', color: '#4A90E2' }}>Work Orders ({report.work_orders.length})</h3>
                {report.work_orders.map((wo, idx) => (
                  <div key={idx} className="work-order-report" style={{ marginBottom: '1.5rem', padding: '1.5rem', background: '#F8FAFC', borderRadius: '12px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '1rem' }}>
                      <div>
                        <strong>WO ID:</strong> {wo.work_order.id}
                      </div>
                      <span className={`badge ${wo.work_order.packing_status === 'COMPLETED' ? 'badge-success' : 'badge-warning'}`}>
                        {wo.work_order.packing_status}
                      </span>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem', marginBottom: '1rem' }}>
                      <div>
                        <div className="info-label">MPL/Station</div>
                        <div className="info-value">{wo.work_order.assigned_mpl} / {wo.work_order.assigned_station || '-'}</div>
                      </div>
                      <div>
                        <div className="info-label">Current Step</div>
                        <div className="info-value">{wo.work_order.current_step}/27</div>
                      </div>
                      <div>
                        <div className="info-label">Scans Captured</div>
                        <div className="info-value">{wo.scans.length}</div>
                      </div>
                      <div>
                        <div className="info-label">Photos Captured</div>
                        <div className="info-value">{wo.photos.length}</div>
                      </div>
                      <div>
                        <div className="info-label">Weights Recorded</div>
                        <div className="info-value">{wo.weights.length}</div>
                      </div>
                      <div>
                        <div className="info-label">Audit Entries</div>
                        <div className="info-value">{wo.audit_trail.length}</div>
                      </div>
                    </div>

                    {wo.scans.length > 0 && (
                      <details style={{ marginTop: '1rem' }}>
                        <summary style={{ cursor: 'pointer', fontWeight: 500, marginBottom: '0.5rem' }}>View Scans ({wo.scans.length})</summary>
                        <div style={{ paddingLeft: '1rem' }}>
                          {wo.scans.map((scan, i) => (
                            <div key={i} style={{ fontSize: '0.875rem', padding: '0.5rem 0', borderBottom: '1px solid #E2E8F0' }}>
                              <strong>Step {scan.step_number}:</strong> {scan.scan_type} - {scan.barcode}
                            </div>
                          ))}
                        </div>
                      </details>
                    )}

                    {wo.weights.length > 0 && (
                      <details style={{ marginTop: '1rem' }}>
                        <summary style={{ cursor: 'pointer', fontWeight: 500, marginBottom: '0.5rem' }}>View Weights ({wo.weights.length})</summary>
                        <div style={{ paddingLeft: '1rem' }}>
                          {wo.weights.map((weight, i) => (
                            <div key={i} style={{ fontSize: '0.875rem', padding: '0.5rem 0', borderBottom: '1px solid #E2E8F0' }}>
                              <strong>{weight.weight_type}:</strong> {weight.weight_value}t
                            </div>
                          ))}
                        </div>
                      </details>
                    )}

                    {wo.photos.length > 0 && (
                      <details style={{ marginTop: '1rem' }}>
                        <summary style={{ cursor: 'pointer', fontWeight: 500, marginBottom: '0.5rem' }}>View Photos ({wo.photos.length})</summary>
                        <div style={{ paddingLeft: '1rem' }}>
                          {wo.photos.map((photo, i) => (
                            <div key={i} style={{ fontSize: '0.875rem', padding: '0.5rem 0', borderBottom: '1px solid #E2E8F0' }}>
                              <strong>Step {photo.step_number}:</strong> {photo.filename}
                            </div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <style jsx>{`
        .info-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
          gap: 1rem;
        }
        .info-item {
          padding: 0.75rem;
          background: white;
          border-radius: 8px;
        }
        .info-label {
          font-size: 0.75rem;
          color: #64748B;
          margin-bottom: 0.25rem;
        }
        .info-value {
          font-weight: 600;
          color: #1E293B;
        }
      `}</style>
    </div>
  );
}

export default Reports;