import React, { useState } from 'react';
import { Pallet, LoadType, PalletStatus } from '../types';
import { palletService } from '../services/pallets';
import CameraScanner from '../components/CameraScanner';

const PalletScanPage: React.FC = () => {
  const [palletId, setPalletId] = useState('');
  const [pallet, setPallet] = useState<Pallet | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [manualEntry, setManualEntry] = useState(false);
  const [itemLines, setItemLines] = useState([{ item_code: '', control_number: '', batch_number: '', quantity: '' }]);

  const handleScan = async () => {
    if (!palletId.trim()) {
      setError('Please enter or scan a pallet ID');
      return;
    }

    setLoading(true);
    setError('');
    setSuccess('');

    try {
      const scannedPallet = await palletService.scanPallet(palletId);
      setPallet(scannedPallet);
      setSuccess(`Pallet ${palletId} scanned successfully`);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to scan pallet');
    } finally {
      setLoading(false);
    }
  };

  const handleWrap = async () => {
    if (!pallet) return;

    setLoading(true);
    setError('');
    setSuccess('');

    try {
      const wrappedPallet = await palletService.wrapPallet(pallet.pallet_id);
      setPallet(wrappedPallet);
      setSuccess('Pallet marked as wrapped');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to wrap pallet');
    } finally {
      setLoading(false);
    }
  };

  const handleReadyForPutaway = async () => {
    if (!pallet) return;

    setLoading(true);
    setError('');
    setSuccess('');

    try {
      const readyPallet = await palletService.markReadyForPutaway(pallet.pallet_id);
      setPallet(readyPallet);
      setSuccess('Pallet marked as ready for put-away');
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to mark ready for put-away');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateNew = async () => {
    if (!palletId.trim()) {
      setError('Please enter a pallet ID');
      return;
    }
    const incompleteLine = itemLines.some((line) => {
      const touched = line.item_code.trim() || line.control_number.trim() || line.batch_number.trim() || line.quantity.trim();
      return Boolean(touched) && (!line.item_code.trim() || !line.control_number.trim() || Number(line.quantity) <= 0);
    });
    if (incompleteLine) {
      setError('Complete the item code, control number, and positive quantity for each entered line.');
      return;
    }

    setLoading(true);
    setError('');
    setSuccess('');

    try {
      const newPallet = await palletService.createPallet({
        pallet_id: palletId,
        load_type: LoadType.STORAGE,
        item_lines: itemLines
          .filter((line) => line.item_code.trim() && line.control_number.trim() && Number(line.quantity) > 0)
          .map((line) => ({ ...line, quantity: Number(line.quantity) })),
      });
      setPallet(newPallet);
      setSuccess(`Pallet ${palletId} created successfully`);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to create pallet');
    } finally {
      setLoading(false);
    }
  };

  const resetForm = () => {
    setPalletId('');
    setPallet(null);
    setError('');
    setSuccess('');
    setItemLines([{ item_code: '', control_number: '', batch_number: '', quantity: '' }]);
  };

  const getStatusBadgeClass = (status: PalletStatus) => {
    switch (status) {
      case PalletStatus.RECEIVED:
      case PalletStatus.SCANNED:
        return 'badge-info';
      case PalletStatus.WRAPPED:
        return 'badge-warning';
      case PalletStatus.READY_FOR_PUTAWAY:
        return 'badge-success';
      case PalletStatus.IN_RACK_HOLD:
        return 'badge-info';
      case PalletStatus.RELEASED:
      case PalletStatus.DISPATCHED:
        return 'badge-success';
      default:
        return 'badge-warning';
    }
  };

  return (
    <div>
      <h1 style={{ marginBottom: '30px' }}>Scan Pallet</h1>

      <div className="card">
        <div style={{ marginBottom: '20px' }}>
          <button
            onClick={() => setManualEntry(!manualEntry)}
            className="button button-primary"
          >
            {manualEntry ? 'Use Scanner' : 'Manual Entry'}
          </button>
        </div>

        {manualEntry ? (
          <div className="form-group">
            <label className="label">Pallet ID</label>
            <input
              type="text"
              className="input"
              value={palletId}
              onChange={(e) => setPalletId(e.target.value)}
              placeholder="Enter pallet ID manually"
            />
          </div>
        ) : (
          <>
            <CameraScanner enabled={!manualEntry} onScan={setPalletId} />
            <div className="form-group">
              <label className="label">Scanned pallet ID</label>
            <input className="input" value={palletId} onChange={(e) => setPalletId(e.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); void handleScan(); } }} autoFocus placeholder="Scan a code or enter pallet ID" />
            </div>
          </>
        )}

        <section aria-label="Pallet item lines" style={{ marginBottom: 20 }}>
          <h2>Item lines (optional)</h2>
          {itemLines.map((line, index) => (
            <div className="grid grid-2" key={index} style={{ marginBottom: 10 }}>
              <input className="input" aria-label={`Item code ${index + 1}`} value={line.item_code} onChange={(event) => setItemLines((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, item_code: event.target.value } : row))} placeholder="Product code" />
              <input className="input" aria-label={`Control number ${index + 1}`} value={line.control_number} onChange={(event) => setItemLines((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, control_number: event.target.value } : row))} placeholder="Control number" />
              <input className="input" aria-label={`Batch number ${index + 1}`} value={line.batch_number} onChange={(event) => setItemLines((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, batch_number: event.target.value } : row))} placeholder="Batch number" />
              <input className="input" aria-label={`Quantity ${index + 1}`} type="number" min="0.01" step="0.01" value={line.quantity} onChange={(event) => setItemLines((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, quantity: event.target.value } : row))} placeholder="Required quantity" />
              {itemLines.length > 1 && <button type="button" className="button button-warning" onClick={() => setItemLines((rows) => rows.filter((_, rowIndex) => rowIndex !== index))}>Remove line</button>}
            </div>
          ))}
          <button type="button" className="button button-warning" onClick={() => setItemLines((rows) => [...rows, { item_code: '', control_number: '', batch_number: '', quantity: '' }])}>Add item line</button>
        </section>

        <div style={{ display: 'flex', gap: '10px', marginBottom: '20px' }}>
          <button
            onClick={handleScan}
            className="button button-primary"
            disabled={loading}
          >
            {loading ? 'Scanning...' : 'Scan'}
          </button>
          <button
            onClick={handleCreateNew}
            className="button button-success"
            disabled={loading}
          >
            {loading ? 'Creating...' : 'Create New'}
          </button>
          <button
            onClick={resetForm}
            className="button button-warning"
            disabled={loading}
          >
            Reset
          </button>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {success && <div className="alert alert-success">{success}</div>}
      </div>

      {pallet && (
        <div className="card">
          <h2 style={{ marginBottom: '20px' }}>Pallet Details</h2>
          
          <div className="grid grid-2" style={{ marginBottom: '20px' }}>
            <div>
              <label className="label">Pallet ID</label>
              <div style={{ fontSize: '18px', fontWeight: '600' }}>{pallet.pallet_id}</div>
            </div>
            <div>
              <label className="label">Status</label>
              <span className={`badge ${getStatusBadgeClass(pallet.status)}`}>
                {pallet.status}
              </span>
            </div>
            <div>
              <label className="label">Load Type</label>
              <div>{pallet.load_type}</div>
            </div>
            <div>
              <label className="label">Batch Number</label>
              <div>{pallet.batch_number || 'N/A'}</div>
            </div>
            <div>
              <label className="label">Quantity</label>
              <div>{pallet.quantity || 'N/A'}</div>
            </div>
            <div>
              <label className="label">Received</label>
              <div>{pallet.received_datetime ? new Date(pallet.received_datetime).toLocaleString() : 'N/A'}</div>
            </div>
          </div>

          {pallet.item_lines?.length ? (
            <div className="table-container" style={{ marginBottom: 20 }}>
              <h3>Registered item lines</h3>
              <table>
                <thead><tr><th>Product Code</th><th>Control Number</th><th>Batch</th><th>Quantity</th><th>Active</th></tr></thead>
                <tbody>{pallet.item_lines.map((line) => (
                  <tr key={line.id}>
                    <td>{line.item_code || 'Missing'}</td><td>{line.control_number || 'Missing'}</td>
                    <td>{line.batch_number || '—'}</td><td>{line.quantity}</td><td>{line.active ? 'Yes' : 'No'}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : null}

          {pallet.status === PalletStatus.RECEIVED || pallet.status === PalletStatus.SCANNED ? (
            <button
              onClick={handleWrap}
              className="button button-success"
              style={{ fontSize: '18px', padding: '16px 32px' }}
              disabled={loading}
            >
              Mark as Wrapped
            </button>
          ) : null}

          {pallet.status === PalletStatus.WRAPPED ? (
            <button
              onClick={handleReadyForPutaway}
              className="button button-success"
              style={{ fontSize: '18px', padding: '16px 32px' }}
              disabled={loading}
            >
              Mark Ready for Put-away
            </button>
          ) : null}

          {pallet.status === PalletStatus.READY_FOR_PUTAWAY ? (
            <div className="alert alert-success">
              Pallet is ready for put-away. Forklift operator will handle put-away.
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
};

export default PalletScanPage;
