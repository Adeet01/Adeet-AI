/**
 * ADEET AI — CLIENT API CLIENT
 * Connects web frontend to update and release endpoints.
 */

const AdeetAPI = {
  baseUrl: '',

  async checkUpdate(platform = 'windows', arch = 'x64', currentVersion = '1.0.0') {
    try {
      const res = await fetch(`${this.baseUrl}/api/updates/latest?platform=${encodeURIComponent(platform)}&arch=${encodeURIComponent(arch)}&version=${encodeURIComponent(currentVersion)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } catch (err) {
      console.warn('[AdeetAPI] Failed to fetch updates:', err);
      return null;
    }
  },

  async getReleases(platform = null) {
    try {
      const url = platform ? `${this.baseUrl}/api/releases?platform=${encodeURIComponent(platform)}` : `${this.baseUrl}/api/releases`;
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } catch (err) {
      console.warn('[AdeetAPI] Failed to fetch releases:', err);
      return { status: 'error', releases: [] };
    }
  },

  async getReleaseById(releaseId) {
    try {
      const res = await fetch(`${this.baseUrl}/api/releases/${releaseId}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } catch (err) {
      return { status: 'error', message: err.message };
    }
  },

  // Creator Dashboard API Calls
  async getCreatorStats(token) {
    const res = await fetch(`${this.baseUrl}/api/creator/dashboard/stats`, {
      headers: { 'Authorization': `Bearer ${token}` }
    });
    return await res.json();
  },

  async createDraftRelease(token, data) {
    const res = await fetch(`${this.baseUrl}/api/creator/releases`, {
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(data)
    });
    return await res.json();
  },

  async uploadBinary(token, formData, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${this.baseUrl}/api/creator/releases/upload`);
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);

      if (onProgress && xhr.upload) {
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) {
            onProgress(Math.round((e.loaded / e.total) * 100));
          }
        };
      }

      xhr.onload = () => {
        try {
          const data = JSON.parse(xhr.responseText);
          resolve(data);
        } catch (e) {
          reject(e);
        }
      };
      xhr.onerror = () => reject(new Error('Network upload failed.'));
      xhr.send(formData);
    });
  },

  async publishRelease(token, releaseId) {
    const res = await fetch(`${this.baseUrl}/api/creator/releases/${releaseId}/publish`, {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    return await res.json();
  },

  async withdrawRelease(token, releaseId) {
    const res = await fetch(`${this.baseUrl}/api/creator/releases/${releaseId}/withdraw`, {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    return await res.json();
  }
};
