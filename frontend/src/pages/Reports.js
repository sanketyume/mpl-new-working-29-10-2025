import { useState, useContext } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AuthContext } from '../App';
import { FileText, Package, BarChart3 } from 'lucide-react';
import { Button } from '../components/ui/button';

function Reports() {
  const { user } = useContext(AuthContext);
  const navigate = useNavigate();

  const reports = [
    {
      id: 'coil-packing',
      title: 'Coil Packing Report',
      description: 'Comprehensive step-wise packing report with images, scans, and weights',
      icon: Package,
      path: '/reports/coil-packing',
      color: '#10B981'
    },
    {
      id: 'work-order-summary',
      title: 'Work Order Summary',
      description: 'Overview of work orders with status and completion metrics',
      icon: FileText,
      path: '/reports/work-order-summary',
      color: '#3B82F6',
      comingSoon: true
    },
    {
      id: 'station-productivity',
      title: 'Station Productivity',
      description: 'Analyze station performance and operator efficiency',
      icon: BarChart3,
      path: '/reports/station-productivity',
      color: '#F59E0B',
      comingSoon: true
    }
  ];

  return (
    <div style={{ minHeight: '100vh', background: '#F7FAFC' }}>
      <div style={{ padding: '2rem' }}>
        <div style={{ marginBottom: '2rem' }}>
          <h1 style={{ fontSize: '2rem', fontWeight: 700, marginBottom: '0.5rem' }}>Reports</h1>
          <p style={{ color: '#64748B' }}>Generate and view packing reports</p>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1.5rem' }}>
          {reports.map((report) => {
            const Icon = report.icon;
            return (
              <div
                key={report.id}
                style={{
                  background: 'white',
                  borderRadius: '12px',
                  padding: '1.5rem',
                  boxShadow: '0 1px 3px rgba(0,0,0,0.1)',
                  cursor: report.comingSoon ? 'not-allowed' : 'pointer',
                  opacity: report.comingSoon ? 0.6 : 1,
                  transition: 'all 0.2s',
                  position: 'relative'
                }}
                onClick={() => !report.comingSoon && navigate(report.path)}
              >
                {report.comingSoon && (
                  <div style={{
                    position: 'absolute',
                    top: '1rem',
                    right: '1rem',
                    background: '#FEF3C7',
                    color: '#92400E',
                    fontSize: '0.75rem',
                    padding: '0.25rem 0.5rem',
                    borderRadius: '4px',
                    fontWeight: 600
                  }}>
                    Coming Soon
                  </div>
                )}
                <div style={{
                  width: '48px',
                  height: '48px',
                  borderRadius: '8px',
                  background: `${report.color}20`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  marginBottom: '1rem'
                }}>
                  <Icon size={24} color={report.color} />
                </div>
                <h3 style={{ fontSize: '1.125rem', fontWeight: 600, marginBottom: '0.5rem' }}>
                  {report.title}
                </h3>
                <p style={{ fontSize: '0.875rem', color: '#64748B', marginBottom: '1rem' }}>
                  {report.description}
                </p>
                {!report.comingSoon && (
                  <Button variant="outline" style={{ width: '100%' }}>
                    Generate Report
                  </Button>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export default Reports;
