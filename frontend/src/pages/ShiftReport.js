import { useState, useContext, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { AuthContext, API } from '../App';
import axios from 'axios';
import { toast } from 'sonner';
import { ArrowLeft, Download, Search, Clock, CheckCircle, AlertCircle, TrendingUp, Package } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';

function ShiftReport() {
  const { user } = useContext(AuthContext);
  const navigate = useNavigate();
  const [date, setDate] = useState(new Date().toISOString().split('T')[0]);
  const [shiftId, setShiftId] = useState('');
  const [shifts, setShifts] = useState([]);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);

  // Fetch shifts on component mount
  useEffect(() => {
    const fetchShifts = async () => {
      try {
        const response = await axios.get(`${API}/shifts`);
        setShifts(response.data);
        if (response.data.length > 0 && !shiftId) {
          // ID is already a string (UUID) from database, no need to convert
          setShiftId(response.data[0].id);
        }
      } catch (error) {
        console.error('Failed to fetch shifts:', error);
        toast.error('Failed to fetch shifts');
      }
    };
    
    fetchShifts();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const fetchReport = async () => {
    if (!date || !shiftId) {
      toast.error('Please select date and shift');
      return;
    }

    setLoading(true);
    try {
      const response = await axios.get(`${API}/reports/shift`, {
        params: { date, shift_id: shiftId }
      });
      setReport(response.data);
      toast.success('Shift report generated successfully');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Failed to generate shift report');
      setReport(null);
    } finally {
      setLoading(false);
    }
  };

  const downloadPDF = () => {
    window.print();
    toast.success('Use Print dialog to save as PDF');
  };

  const formatDateTime = (dateString) => {
    if (!dateString) return 'N/A';
    return new Date(dateString).toLocaleString('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  const getStatusBadge = (status) => {
    const statusConfig = {
      COMPLETED: { bg: '#DCFCE7', color: '#166534', label: 'Completed' },
      IN_PROGRESS: { bg: '#DBEAFE', color: '#1E40AF', label: 'In Progress' },
      PAUSED: { bg: '#FEF3C7', color: '#92400E', label: 'Paused' },
      PENDING: { bg: '#F3F4F6', color: '#374151', label: 'Pending' },
      ABORTED: { bg: '#FEE2E2', color: '#991B1B', label: 'Aborted' }
    };

    const config = statusConfig[status] || statusConfig.PENDING;
    return (
      <span style={{
        background: config.bg,
        color: config.color,
        padding: '0.25rem 0.75rem',
        borderRadius: '12px',
        fontSize: '0.875rem',
        fontWeight: 600
      }}>
        {config.label}
      </span>
    );
  };

  return (
    <div className="page-container">
      <div className="main-content">
        <div style={{ minHeight: '100vh', background: '#F7FAFC' }}>
          {/* Header - Hide in print */}
          <div className="no-print" style={{ background: 'white', borderBottom: '1px solid #E2E8F0', padding: '1rem 2rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
                <Button variant="ghost" onClick={() => navigate('/reports')}>
                  <ArrowLeft size={20} />
                </Button>
                <h1 style={{ fontSize: '1.5rem', fontWeight: 700 }}>Shift Report</h1>
              </div>
              {report && (
                <Button onClick={downloadPDF} variant="outline">
                  <Download size={18} style={{ marginRight: '0.5rem' }} />
                  Download PDF
                </Button>
              )}
            </div>
          </div>

      {/* Search Section - Hide in print */}
      <div className="no-print" style={{ padding: '2rem', background: 'white', margin: '1rem 2rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' }}>
        <div style={{ display: 'flex', gap: '1rem', alignItems: 'end' }}>
          <div style={{ flex: 1 }}>
            <Label htmlFor="date">Date</Label>
            <Input
              id="date"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </div>
          <div style={{ flex: 1 }}>
            <Label htmlFor="shift">Shift</Label>
            <select
              id="shift"
              value={shiftId}
              onChange={(e) => setShiftId(e.target.value)}
              style={{
                width: '100%',
                padding: '0.5rem 0.75rem',
                borderRadius: '6px',
                border: '1px solid #CBD5E0',
                fontSize: '0.875rem',
                background: 'white'
              }}
            >
              <option value="">Select Shift</option>
              {shifts.map((shift) => (
                <option key={shift.id} value={shift.id}>
                  {shift.name} ({shift.start_time} - {shift.end_time})
                </option>
              ))}
            </select>
          </div>
          <Button onClick={fetchReport} disabled={loading}>
            <Search size={18} style={{ marginRight: '0.5rem' }} />
            {loading ? 'Loading...' : 'Generate Report'}
          </Button>
        </div>
      </div>

      {/* Report Display */}
      {report && (
        <div style={{ padding: '2rem' }}>
          {/* Report Header - Print visible */}
          <div style={{ background: 'white', padding: '2rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)', marginBottom: '1.5rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <div>
                <h2 style={{ fontSize: '1.875rem', fontWeight: 700, color: '#1E293B' }}>
                  Shift Report
                </h2>
                <p style={{ color: '#64748B', marginTop: '0.25rem' }}>
                  {report.report_metadata.shift_name} - {new Date(date).toLocaleDateString('en-IN', { day: '2-digit', month: 'long', year: 'numeric' })}
                </p>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: '0.875rem', color: '#64748B' }}>Report ID</div>
                <div style={{ fontSize: '1rem', fontWeight: 600, color: '#1E293B' }}>
                  {report.report_metadata.report_id}
                </div>
              </div>
            </div>
          </div>

          {/* Shift Summary Cards */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
            <div style={{ background: 'white', padding: '1.5rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '0.5rem' }}>
                <Package size={24} color="#3B82F6" />
                <div style={{ fontSize: '0.875rem', color: '#64748B', fontWeight: 500 }}>Coils Planned</div>
              </div>
              <div style={{ fontSize: '2rem', fontWeight: 700, color: '#1E293B' }}>
                {report.shift_summary.coils_planned}
              </div>
            </div>

            <div style={{ background: 'white', padding: '1.5rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '0.5rem' }}>
                <CheckCircle size={24} color="#10B981" />
                <div style={{ fontSize: '0.875rem', color: '#64748B', fontWeight: 500 }}>Coils Completed</div>
              </div>
              <div style={{ fontSize: '2rem', fontWeight: 700, color: '#10B981' }}>
                {report.shift_summary.coils_completed}
              </div>
            </div>

            <div style={{ background: 'white', padding: '1.5rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '0.5rem' }}>
                <Clock size={24} color="#F59E0B" />
                <div style={{ fontSize: '0.875rem', color: '#64748B', fontWeight: 500 }}>Coils Pending</div>
              </div>
              <div style={{ fontSize: '2rem', fontWeight: 700, color: '#F59E0B' }}>
                {report.shift_summary.coils_pending}
              </div>
            </div>

            <div style={{ background: 'white', padding: '1.5rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '0.5rem' }}>
                <TrendingUp size={24} color="#8B5CF6" />
                <div style={{ fontSize: '0.875rem', color: '#64748B', fontWeight: 500 }}>Performance</div>
              </div>
              <div style={{ fontSize: '2rem', fontWeight: 700, color: '#8B5CF6' }}>
                {report.shift_summary.performance_percentage}%
              </div>
            </div>
          </div>

          {/* Coil Details Table */}
          <div style={{ background: 'white', padding: '1.5rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)', marginBottom: '1.5rem' }}>
            <h3 style={{ fontSize: '1.25rem', fontWeight: 700, marginBottom: '1rem', color: '#1E293B' }}>
              Coil Details
            </h3>
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ borderBottom: '2px solid #E2E8F0' }}>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Coil ID</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Status</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Last Step</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Operator</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Started At</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Completed At</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>MPL</th>
                    <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Station</th>
                  </tr>
                </thead>
                <tbody>
                  {report.coil_details.length === 0 ? (
                    <tr>
                      <td colSpan="8" style={{ padding: '2rem', textAlign: 'center', color: '#64748B' }}>
                        No coils processed during this shift
                      </td>
                    </tr>
                  ) : (
                    report.coil_details.map((coil, index) => (
                      <tr key={index} style={{ borderBottom: '1px solid #E2E8F0' }}>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', fontWeight: 600, color: '#1E293B' }}>
                          {coil.coil_id}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem' }}>
                          {getStatusBadge(coil.status)}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.last_step_name}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.operator_name}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {formatDateTime(coil.started_at)}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.completed_at ? formatDateTime(coil.completed_at) : '-'}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.assigned_mpl || '-'}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.assigned_station || '-'}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Incomplete Coils Section */}
          {report.incomplete_coils.length > 0 && (
            <div style={{ background: 'white', padding: '1.5rem', borderRadius: '8px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem' }}>
                <AlertCircle size={20} color="#F59E0B" />
                <h3 style={{ fontSize: '1.25rem', fontWeight: 700, color: '#1E293B' }}>
                  Incomplete Coils ({report.incomplete_coils.length})
                </h3>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                  <thead>
                    <tr style={{ borderBottom: '2px solid #E2E8F0' }}>
                      <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Coil ID</th>
                      <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Status</th>
                      <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Last Completed Step</th>
                      <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Operator</th>
                      <th style={{ padding: '0.75rem', textAlign: 'left', fontSize: '0.875rem', fontWeight: 600, color: '#64748B' }}>Station</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.incomplete_coils.map((coil, index) => (
                      <tr key={index} style={{ borderBottom: '1px solid #E2E8F0', background: coil.status === 'PAUSED' ? '#FEF3C7' : 'transparent' }}>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', fontWeight: 600, color: '#1E293B' }}>
                          {coil.coil_id}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem' }}>
                          {getStatusBadge(coil.status)}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.last_step_name}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.operator_name}
                        </td>
                        <td style={{ padding: '0.75rem', fontSize: '0.875rem', color: '#64748B' }}>
                          {coil.assigned_station || '-'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Print Styles */}
      <style>{`
        @media print {
          .no-print {
            display: none !important;
          }
          body {
            background: white !important;
          }
          @page {
            margin: 2cm;
          }
        }
      `}</style>
        </div>
      </div>
    </div>
  );
}

export default ShiftReport;
