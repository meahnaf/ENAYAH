import api from './api';

export interface QCImportResult {
  total_processed: number;
  new_records: number;
  updated_records: number;
  skipped_records: number;
  allocated_records?: number;
  pending_allocations?: number;
  errors: string[];
}

export const qcService = {
  async importCsv(file: File): Promise<QCImportResult> {
    const form = new FormData();
    form.append('file', file);
    const response = await api.post<QCImportResult>('/qc/import/csv', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  },

  async importPastedData(data: string): Promise<QCImportResult> {
    const response = await api.post<QCImportResult>('/qc/import', null, { params: { data } });
    return response.data;
  },
};
