import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../services/api';
import { 
  Users, 
  Activity, 
  Clock, 
  ArrowRight,
  ShieldAlert,
  RefreshCw,
  ClipboardList,
  Calendar
} from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import Header from '../components/Header';

const DoctorDashboard = ({ user }) => {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [reviewQueue, setReviewQueue] = useState([]);
  const [followups, setFollowups] = useState([]);

  const loadDashboard = async (silent = false) => {
    try {
      if (!silent) setLoading(true);
      else setRefreshing(true);
      
      const [res, queueData, fuData] = await Promise.all([
        api.getDoctorDashboard(),
        api.clinicalReviews.getQueue().catch(() => []),
        api.getFollowups().catch(() => [])
      ]);
      
      setData(res);
      setReviewQueue(queueData);
      setFollowups(fuData);
      setError('');
    } catch (e) {
      setError('Failed to fetch dashboard metrics: ' + (e.message || e));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadDashboard();
    
    // Auto-refresh doctor dashboard data every 8 seconds to reflect incoming screenings!
    const interval = setInterval(() => {
      loadDashboard(true);
    }, 8000);

    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <div className="main-content" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '60vh' }}>
        <div style={{ fontSize: '1.2rem', color: 'var(--text-secondary)' }}>Loading Dashboard Analytics...</div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="main-content" style={{ padding: '20px', textAlign: 'center' }}>
        <div className="glass" style={{ padding: '32px', maxWidth: '500px', margin: '40px auto', borderRadius: '16px' }}>
          <ShieldAlert size={48} color="var(--danger)" style={{ marginBottom: '16px' }} />
          <h3 style={{ marginBottom: '12px', color: 'var(--text-primary)' }}>Connection Issue</h3>
          <p style={{ color: 'var(--text-secondary)', marginBottom: '24px', fontSize: '0.95rem' }}>
            {error || 'No dashboard data available.'}
          </p>
          <button 
            onClick={() => loadDashboard(false)} 
            className="btn btn-primary"
            style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}
          >
            <RefreshCw size={16} />
            <span>Retry Connecting</span>
          </button>
        </div>
      </div>
    );
  }

  const { kpis, high_risk_patients, location_breakdown } = data;

  const handleRowClick = (patientId) => {
    navigate(`/patients/${patientId}`);
  };

  return (
    <div className="main-content">
      <style>{`
        @keyframes spin {
          0% { transform: rotate(0deg); }
          100% { transform: rotate(360deg); }
        }
        .spin {
          animation: spin 1s linear infinite;
        }
      `}</style>
      <Header title="Doctor Risk Assessment Dashboard" user={user} />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', margin: 0 }}>
          Clinical risk evaluation & jurisdiction tracking (Live Updates Active)
        </p>
        <button 
          onClick={() => loadDashboard(true)} 
          className="btn btn-secondary"
          disabled={refreshing}
          style={{ display: 'flex', alignItems: 'center', gap: '8px' }}
        >
          <RefreshCw size={16} className={refreshing ? 'spin' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      {/* KPI Cards Grid */}
      <div className="kpi-grid">
        <div className="glass kpi-card">
          <div className="kpi-header">
            <span>Total Patients</span>
            <div className="kpi-icon-wrapper" style={{ background: 'rgba(14, 165, 233, 0.1)', color: 'var(--primary)' }}>
              <Users size={18} />
            </div>
          </div>
          <div className="kpi-val">{kpis.total_patients}</div>
        </div>

        <div className="glass kpi-card" style={{ borderLeft: '3px solid var(--danger)' }}>
          <div className="kpi-header">
            <span>High Risk Patients</span>
            <div className="kpi-icon-wrapper" style={{ background: 'rgba(239, 68, 68, 0.1)', color: 'var(--danger)' }}>
              <ShieldAlert size={18} />
            </div>
          </div>
          <div className="kpi-val" style={{ color: 'var(--danger)' }}>{kpis.high_risk}</div>
        </div>

        <div className="glass kpi-card" style={{ borderLeft: '3px solid var(--warning)' }}>
          <div className="kpi-header">
            <span>Medium Risk Patients</span>
            <div className="kpi-icon-wrapper" style={{ background: 'rgba(245, 158, 11, 0.1)', color: 'var(--warning)' }}>
              <Activity size={18} />
            </div>
          </div>
          <div className="kpi-val" style={{ color: 'var(--warning)' }}>{kpis.medium_risk}</div>
        </div>

        <div className="glass kpi-card">
          <div className="kpi-header">
            <span>Pending Follow-ups</span>
            <div className="kpi-icon-wrapper" style={{ background: 'rgba(16, 185, 129, 0.1)', color: 'var(--secondary)' }}>
              <Clock size={18} />
            </div>
          </div>
          <div className="kpi-val">{kpis.pending_followups}</div>
        </div>
      </div>

      {/* Main Dashboard Rows */}
      <div className="dashboard-row">
        {/* Table Side */}
        <div className="glass" style={{ padding: '24px' }}>
          <h3 className="chart-title">Jurisdiction High-Risk Actions List</h3>
          
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Patient</th>
                  <th>Location</th>
                  <th>Predicted Disease</th>
                  <th>Confidence</th>
                  <th>Assessed Date</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {high_risk_patients.length === 0 ? (
                  <tr>
                    <td colSpan="6" style={{ textAlign: 'center', padding: '40px', color: 'var(--text-secondary)' }}>
                      Great news! No patients currently classified as high-risk.
                    </td>
                  </tr>
                ) : (
                  high_risk_patients.map((hp) => (
                    <tr 
                      key={hp.patient_id} 
                      onClick={() => handleRowClick(hp.patient_id)}
                      style={{ cursor: 'pointer' }}
                    >
                      <td>
                        <div>
                          <div style={{ fontWeight: 600 }}>{hp.name}</div>
                          <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>{hp.patient_code}</span>
                        </div>
                      </td>
                      <td>{hp.location}</td>
                      <td>
                        <span className="badge badge-danger">{hp.disease}</span>
                      </td>
                      <td>
                        <strong style={{ color: 'var(--danger)' }}>{Math.round(hp.probability * 100)}%</strong>
                      </td>
                      <td>{hp.predicted_at ? new Date(hp.predicted_at).toLocaleDateString() : 'N/A'}</td>
                      <td>
                        <button className="btn btn-secondary btn-sm" style={{ padding: '6px 12px' }}>
                          Manage <ArrowRight size={14} />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Breakdown side */}
        <div className="glass chart-card">
          <h3 className="chart-title">Patient Density by Village</h3>
          
          {location_breakdown.length === 0 ? (
            <div style={{ textAlign: 'center', padding: '40px', color: 'var(--text-secondary)' }}>
              No location breakdown data.
            </div>
          ) : (
            <div style={{ height: '300px', width: '100%' }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={location_breakdown}>
                  <XAxis dataKey="location" stroke="var(--text-secondary)" tickLine={false} />
                  <YAxis stroke="var(--text-secondary)" tickLine={false} />
                  <Tooltip 
                    contentStyle={{ 
                      background: '#ffffff', 
                      border: '1px solid var(--border-card)', 
                      borderRadius: '8px',
                      color: 'var(--text-primary)'
                    }} 
                  />
                  <Bar dataKey="patients" fill="var(--primary)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      <div className="dashboard-row" style={{ marginTop: '24px' }}>
        {/* Pending Reviews */}
        <div className="glass" style={{ padding: '24px', flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '20px' }}>
            <ClipboardList color="var(--warning)" />
            <h3 className="chart-title" style={{ margin: 0 }}>Clinical Review Queue</h3>
          </div>
          
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Priority</th>
                  <th>Patient Name</th>
                  <th>Highest Risk</th>
                  <th>Date</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {reviewQueue.length === 0 ? (
                  <tr>
                    <td colSpan="6" style={{ textAlign: 'center', padding: '20px', color: 'var(--text-secondary)' }}>
                      No pending clinical reviews.
                    </td>
                  </tr>
                ) : (
                  reviewQueue.map((rq) => {
                    let badgeClass = 'badge-primary';
                    if (rq.overall_priority === 'URGENT') badgeClass = 'badge-danger';
                    else if (rq.overall_priority === 'HIGH') badgeClass = 'badge-warning';
                    
                    const highestRiskCondition = rq.condition_results.find(c => c.risk_level === rq.overall_priority || (rq.overall_priority === 'MODERATE' && c.risk_level === 'MEDIUM'));
                    const riskLabel = highestRiskCondition ? `${highestRiskCondition.disease} (${rq.overall_priority})` : rq.overall_priority;

                    return (
                      <tr key={rq.id}>
                        <td><span className={`badge ${badgeClass}`}>{rq.overall_priority}</span></td>
                        <td>
                          <div style={{ fontWeight: 600 }}>{rq.patient_name}</div>
                          <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>{rq.patient_code}</span>
                        </td>
                        <td>{riskLabel}</td>
                        <td>{new Date(rq.generated_at).toLocaleDateString()}</td>
                        <td>{rq.status}</td>
                        <td>
                          <button className="btn btn-secondary btn-sm" onClick={() => navigate(`/doctor/reviews/${rq.patient_id}`)}>
                            Review <ArrowRight size={14} />
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Follow-ups */}
        <div className="glass" style={{ padding: '24px', flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '20px' }}>
            <Calendar color="var(--secondary)" />
            <h3 className="chart-title" style={{ margin: 0 }}>Follow-ups Queue</h3>
          </div>
          
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Patient</th>
                  <th>Priority</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {followups.length === 0 ? (
                  <tr>
                    <td colSpan="5" style={{ textAlign: 'center', padding: '20px', color: 'var(--text-secondary)' }}>
                      No follow-ups.
                    </td>
                  </tr>
                ) : (
                  followups.map((fu) => (
                    <tr key={fu.id}>
                      <td>{new Date(fu.followup_date).toLocaleDateString()}</td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{fu.patient_name || fu.patient_id}</div>
                        <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>{fu.patient_code || 'Unknown ID'}</span>
                      </td>
                      <td>
                        <span className={`badge ${fu.priority === 'HIGH' || fu.priority === 'URGENT' ? 'badge-danger' : 'badge-primary'}`}>
                          {fu.priority || 'MEDIUM'}
                        </span>
                      </td>
                      <td>{fu.status}</td>
                      <td>
                        <button className="btn btn-secondary btn-sm" onClick={() => handleRowClick(fu.patient_id)}>
                          Open <ArrowRight size={14} />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};

export default DoctorDashboard;
