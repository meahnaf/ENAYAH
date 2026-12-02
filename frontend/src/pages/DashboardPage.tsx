import React, { useEffect, useState } from 'react';
import { DashboardData } from '../types';
import { dashboardService } from '../services/dashboard';

const STATUS_ORDER = [
  'QC HOLD',
  'PARTIALLY RELEASED',
  'FULLY QC RELEASED',
  'WAITING FOR HOLD TIME',
  'READY TO TRANSFER',
  'TRANSFERRED OUT',
];

const DashboardPage: React.FC = () => {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    dashboardService.getDashboard()
      .then(setData)
      .catch(() => setError('Failed to load dashboard data'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="loading">Loading dashboard...</div>;
  if (error) return <div className="alert alert-error">{error}</div>;
  if (!data) return <div className="empty-state">No data available</div>;

  const reconciliationOk = data.reconciliation.status_counts_reconcile
    && data.rack_reconciliation.reconciles;

  return (
    <div>
      <h1 style={{ marginBottom: '30px' }}>Warehouse Dashboard</h1>

      <h2 style={{ marginBottom: '20px' }}>Operational Pallet Status</h2>
      <div className="grid grid-3" style={{ marginBottom: '30px' }}>
        {STATUS_ORDER.map((status) => (
          <div className="stat-card" key={status}>
            <div className="stat-value">{data.status_counts[status] ?? 0}</div>
            <div className="stat-label">{status}</div>
          </div>
        ))}
      </div>

      <h2 style={{ marginBottom: '20px' }}>Warehouse Reconciliation</h2>
      <div className="grid grid-3" style={{ marginBottom: '20px' }}>
        <div className="stat-card">
          <div className="stat-value">{data.reconciliation.categorized_pallets} / {data.reconciliation.total_pallets}</div>
          <div className="stat-label">Pallets categorized</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{data.metrics.occupied_racks}</div>
          <div className="stat-label">Occupied rack locations</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{data.rack_reconciliation.occupied_locations_without_pallet}</div>
          <div className="stat-label">Occupied locations without a pallet</div>
        </div>
      </div>
      <div className={reconciliationOk ? 'alert alert-success' : 'alert alert-error'}>
        {reconciliationOk
          ? 'Pallet status counts reconcile with pallet records.'
          : `Reconciliation exception: ${data.reconciliation.uncategorized_pallets} uncategorized pallets; ${data.rack_reconciliation.occupied_locations_without_pallet} occupied locations without pallets; ${data.rack_reconciliation.pallets_without_occupied_flag} pallet locations not marked occupied.`}
      </div>
      {data.status_exceptions.length > 0 && (
        <div className="alert alert-error" style={{ marginTop: '12px' }}>
          <strong>Pallet exceptions</strong>
          <ul>
            {data.status_exceptions.map((entry) => (
              <li key={entry.pallet_id}>
                {entry.pallet_id}: {entry.exceptions.join('; ')}
              </li>
            ))}
          </ul>
        </div>
      )}

      <h2 style={{ margin: '30px 0 15px' }}>Ready to Transfer</h2>
      {data.ready_pallets.length === 0 ? (
        <div className="empty-state">No pallets are ready to transfer.</div>
      ) : (
        <div className="table-container">
          <table>
            <thead>
              <tr><th>Pallet ID</th><th>Load Number</th><th>Received</th><th>Status</th></tr>
            </thead>
            <tbody>
              {data.ready_pallets.map((pallet) => (
                <tr key={pallet.pallet_id}>
                  <td>{pallet.pallet_id}</td>
                  <td>{pallet.load_number || '—'}</td>
                  <td>{pallet.received_datetime ? new Date(pallet.received_datetime).toLocaleString() : '—'}</td>
                  <td>{pallet.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export default DashboardPage;
