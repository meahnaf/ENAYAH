import React, { useEffect, useState } from 'react';
import { Pallet, PalletItemLine, PalletStatus } from '../types';
import { palletService } from '../services/pallets';
import { qcService, QCImportResult } from '../services/qc';

const QCPage: React.FC = () => {
  const [qcPending, setQcPending] = useState<Pallet[]>([]);
  const [rackStock, setRackStock] = useState<Pallet[]>([]);
  const [selectedPallet, setSelectedPallet] = useState<Pallet | null>(null);
  const [selectedLines, setSelectedLines] = useState<PalletItemLine[]>([]);
  const [reversalDrafts, setReversalDrafts] = useState<Record<number, { quantity: string; reason: string }>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [reason, setReason] = useState('');
  const [qcFile, setQcFile] = useState<File | null>(null);
  const [pastedQc, setPastedQc] = useState('');
  const [importResult, setImportResult] = useState<QCImportResult | null>(null);

  useEffect(() => {
    loadQcPending();
  }, []);

  const loadQcPending = async () => {
    try {
      const data = await palletService.getPallets({ status: PalletStatus.QC_HOLD });
      setQcPending(data);
      const held = await palletService.getPallets({ status: PalletStatus.IN_RACK_HOLD });
      setRackStock(held);
    } catch (err: any) {
      setError('Failed to load QC pending pallets');
    }
  };

  const handleHold = async () => {
    if (!selectedPallet || !reason.trim()) {
      setError('Please provide a hold reason');
      return;
    }
    setLoading(true);
    setError('');
    setSuccess('');
    try {
      await palletService.qcHoldPallet(selectedPallet.pallet_id, reason.trim());
      setSuccess(`Pallet ${selectedPallet.pallet_id} placed on QC hold`);
      setSelectedPallet(null);
      setReason('');
      loadQcPending();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to place pallet on QC hold');
    } finally {
      setLoading(false);
    }
  };

  const handleApprove = async () => {
    if (!selectedPallet) return;

    setLoading(true);
    setError('');
    setSuccess('');

    try {
      await palletService.qcApprovePallet(selectedPallet.pallet_id);
      setSuccess(`Pallet ${selectedPallet.pallet_id} approved`);
      setSelectedPallet(null);
      setReason('');
      loadQcPending();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to approve pallet');
    } finally {
      setLoading(false);
    }
  };

  const handleReject = async () => {
    if (!selectedPallet || !reason.trim()) {
      setError('Please provide a rejection reason');
      return;
    }

    setLoading(true);
    setError('');
    setSuccess('');

    try {
      await palletService.qcRejectPallet(selectedPallet.pallet_id, reason);
      setSuccess(`Pallet ${selectedPallet.pallet_id} rejected and quarantined`);
      setSelectedPallet(null);
      setReason('');
      loadQcPending();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to reject pallet');
    } finally {
      setLoading(false);
    }
  };

  const selectPallet = async (pallet: Pallet) => {
    setSelectedPallet(pallet);
    setSelectedLines([]);
    setReversalDrafts({});
    setReason('');
    try {
      setSelectedLines(await palletService.getPalletItemLines(pallet.id));
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load item-line QC allocations');
    }
  };

  const handleReverseAllocation = async (line: PalletItemLine, allocation: NonNullable<PalletItemLine['allocations']>[number]) => {
    const draft = reversalDrafts[allocation.id];
    if (!selectedPallet || !draft?.reason.trim() || Number(draft.quantity) <= 0) return;
    setLoading(true);
    setError('');
    setSuccess('');
    try {
      await palletService.reverseQcAllocation(selectedPallet.id, line.id, allocation.id, Number(draft.quantity), draft.reason.trim());
      setSelectedLines(await palletService.getPalletItemLines(selectedPallet.id));
      setSuccess(`QC allocation ${allocation.id} reversed by ${draft.quantity}. The reversal was recorded in pallet history.`);
      setReversalDrafts((current) => ({ ...current, [allocation.id]: { quantity: '', reason: '' } }));
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to reverse QC allocation');
    } finally {
      setLoading(false);
    }
  };

  const refreshQueues = async () => {
    await loadQcPending();
    setRackStock(await palletService.getPallets({ status: PalletStatus.IN_RACK_HOLD }));
  };

  const handleQcImport = async () => {
    if (!qcFile && !pastedQc.trim()) return;
    setLoading(true);
    setError('');
    setSuccess('');
    try {
      const result = qcFile ? await qcService.importCsv(qcFile) : await qcService.importPastedData(pastedQc);
      setImportResult(result);
      setSuccess(`QC import processed ${result.total_processed} rows; ${result.allocated_records || 0} allocations created.`);
      setQcFile(null);
      setPastedQc('');
      await refreshQueues();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'QC import failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <h1 style={{ marginBottom: '30px' }}>QC Management</h1>

      {error && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}

      <section className="card" aria-label="QC release import">
        <h2>Import QC release data</h2>
        <p>Upload a CSV exported from Excel, or paste tab-separated rows with Control Number, Product Code, Release Code, and Quantity.</p>
        <div className="form-group">
          <label className="label" htmlFor="qc-release-file">QC Excel or CSV file</label>
          <input id="qc-release-file" type="file" accept=".xlsx,.csv,.txt,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv,text/plain" onChange={(event) => setQcFile(event.target.files?.[0] || null)} />
        </div>
        <div className="form-group">
          <label className="label" htmlFor="qc-release-paste">Or paste Excel/CSV rows</label>
          <textarea id="qc-release-paste" className="input" rows={4} value={pastedQc} onChange={(event) => setPastedQc(event.target.value)} placeholder="Control Number,Product Code,Release Code,Quantity" />
        </div>
        <button type="button" className="button button-primary" disabled={loading || (!qcFile && !pastedQc.trim())} onClick={() => void handleQcImport()}>
          {loading ? 'Importing...' : 'Import and allocate QC'}
        </button>
        {importResult?.errors?.length ? <ul className="alert alert-warning">{importResult.errors.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul> : null}
      </section>

      <div className="grid grid-2">
        <div className="card">
          <h2 style={{ marginBottom: '20px' }}>QC Pending ({qcPending.length})</h2>
          
          {qcPending.length === 0 ? (
            <div className="empty-state">No pallets pending QC review</div>
          ) : (
            <div style={{ maxHeight: '400px', overflowY: 'auto' }}>
              {qcPending.map((pallet) => (
                <div
                  key={pallet.id}
                  onClick={() => void selectPallet(pallet)}
                  style={{
                    padding: '12px',
                    border: '1px solid #e5e7eb',
                    borderRadius: '4px',
                    marginBottom: '8px',
                    cursor: 'pointer',
                    backgroundColor: selectedPallet?.id === pallet.id ? '#dbeafe' : 'white',
                  }}
                >
                  <div style={{ fontWeight: '600', marginBottom: '4px' }}>{pallet.pallet_id}</div>
                  <div style={{ fontSize: '14px', color: '#6b7280' }}>
                    Batch: {pallet.batch_number || 'N/A'} | Qty: {pallet.quantity || 'N/A'}
                  </div>
                  <div style={{ fontSize: '12px', color: '#9ca3af', marginTop: '4px' }}>
                    Hold Reason: {pallet.hold_reason || 'N/A'}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <h2 style={{ marginBottom: '20px' }}>On-rack stock ({rackStock.length})</h2>
          {rackStock.length === 0 ? <div className="empty-state">No stock on rack</div> : rackStock.map((pallet) => (
            <button key={pallet.id} type="button" onClick={() => void selectPallet(pallet)} className="button button-warning" style={{ display: 'block', width: '100%', marginBottom: 8 }}>
              {pallet.pallet_id} · {pallet.current_location?.location_code || 'Location unknown'}
            </button>
          ))}
        </div>

        <div className="card">
          <h2 style={{ marginBottom: '20px' }}>QC Actions</h2>
          
          {!selectedPallet ? (
            <div className="empty-state">Select a pallet to perform QC actions</div>
          ) : (
            <div>
              <div style={{ marginBottom: '20px' }}>
                <label className="label">Selected Pallet</label>
                <div style={{ fontSize: '18px', fontWeight: '600' }}>{selectedPallet.pallet_id}</div>
                <div style={{ fontSize: '14px', color: '#6b7280' }}>
                  Batch: {selectedPallet.batch_number || 'N/A'} | Qty: {selectedPallet.quantity || 'N/A'}
                </div>
                <div style={{ fontSize: '14px', color: '#6b7280' }}>
                  Location: {selectedPallet.current_location?.location_code || 'N/A'}
                </div>
              </div>

              <section aria-label="QC allocation ledger" style={{ marginBottom: 20 }}>
                <h3>QC allocation ledger</h3>
                {selectedLines.map((line) => (
                  <div key={line.id} style={{ borderTop: '1px solid #e5e7eb', padding: '10px 0' }}>
                    <strong>{line.item_code || 'Unknown item'}</strong> · Control {line.control_number || 'Missing'} · Released {line.qc_summary?.released_qty ?? 0} / {line.quantity}
                    {!line.active && <div>Inactive line · retained for history</div>}
                    {line.allocations?.map((allocation) => (
                      <div key={allocation.id} style={{ margin: '8px 0 12px 12px' }}>
                        Allocation {allocation.id}: {allocation.effective_quantity} effective of {allocation.quantity}; {allocation.reversed_quantity} reversed
                        {line.active && allocation.effective_quantity > 0 && (
                          <div className="grid grid-2" style={{ marginTop: 6 }}>
                            <input className="input" aria-label={`Reversal quantity ${allocation.id}`} type="number" min="0.01" max={allocation.effective_quantity} step="0.01" value={reversalDrafts[allocation.id]?.quantity || ''} onChange={(event) => setReversalDrafts((current) => ({ ...current, [allocation.id]: { quantity: event.target.value, reason: current[allocation.id]?.reason || '' } }))} placeholder="Quantity to reverse" />
                            <input className="input" aria-label={`Reversal reason ${allocation.id}`} value={reversalDrafts[allocation.id]?.reason || ''} onChange={(event) => setReversalDrafts((current) => ({ ...current, [allocation.id]: { quantity: current[allocation.id]?.quantity || '', reason: event.target.value } }))} placeholder="Required correction reason" />
                            <button type="button" className="button button-warning" disabled={loading || !reversalDrafts[allocation.id]?.reason.trim() || Number(reversalDrafts[allocation.id]?.quantity) <= 0 || Number(reversalDrafts[allocation.id]?.quantity) > allocation.effective_quantity} onClick={() => void handleReverseAllocation(line, allocation)}>Record partial reversal</button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ))}
                {selectedLines.length === 0 && <div className="empty-state">Loading item-line allocations...</div>}
              </section>

              <div className="form-group">
                <label className="label">Reason (for reject/hold)</label>
                <textarea
                  className="input"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Enter reason for rejection or hold..."
                  rows={3}
                />
              </div>

              <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                {selectedPallet.status === PalletStatus.QC_HOLD ? <>
                  <button onClick={handleApprove} className="button button-success" disabled={loading}>
                    {loading ? 'Processing...' : 'Approve'}
                  </button>
                  <button onClick={handleReject} className="button button-danger" disabled={loading || !reason.trim()}>
                    {loading ? 'Processing...' : 'Reject'}
                  </button>
                </> : <button onClick={handleHold} className="button button-warning" disabled={loading || !reason.trim()}>
                  {loading ? 'Processing...' : 'Place on QC hold'}
                </button>}
                <button
                  onClick={() => setSelectedPallet(null)}
                  className="button button-warning"
                  disabled={loading}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default QCPage;
