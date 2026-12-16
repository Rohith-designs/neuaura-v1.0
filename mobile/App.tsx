import React, { useState } from 'react';
import {
  Alert,
  SafeAreaView,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { formatINR, mobileFetch, type ConsentStatus } from './src/api';

function makeSubmissionKey(sessionId: string): string {
  return `mob-${sessionId.slice(0, 8)}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function App() {
  const [apiUrl, setApiUrl] = useState('http://10.0.2.2:8000');
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<any>(null);
  const [tables, setTables] = useState<any[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [consentStatus, setConsentStatus] = useState<ConsentStatus>('PENDING');
  const [transcript, setTranscript] = useState(
    'Do chicken biryani, ek less spicy, ek bina onion ke, aur do fresh lime soda.'
  );
  const [draft, setDraft] = useState<any>(null);
  const [confirmKey, setConfirmKey] = useState<string>('');
  const [submitting, setSubmitting] = useState(false);
  const [orders, setOrders] = useState<any[]>([]);

  async function demoSignIn() {
    try {
      const res = await mobileFetch(
        '/api/auth/demo-login',
        null,
        { method: 'POST', body: JSON.stringify({ username: 'waiter' }) },
        apiUrl
      );
      setToken(res.access_token);
      setUser(res.user);
      const t = await mobileFetch('/api/tables', res.access_token, {}, apiUrl);
      setTables(t);
    } catch (e: any) {
      Alert.alert('Connection Error', e.message);
    }
  }

  async function pairDevice() {
    try {
      await mobileFetch(
        '/api/devices/pair',
        token,
        { method: 'POST', body: JSON.stringify({ device_code: 'NEU-001', pairing_code: '1001' }) },
        apiUrl
      );
      Alert.alert('Paired', 'Connected to NEUAURA One (NEU-001)');
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  }

  async function openTable(tableId: string) {
    try {
      const sess = await mobileFetch(
        '/api/sessions',
        token,
        { method: 'POST', body: JSON.stringify({ table_id: tableId, customer_count: 2 }) },
        apiUrl
      );
      setSelectedSessionId(sess.id);
      setConsentStatus((sess.consent_status as ConsentStatus) || 'PENDING');
      setDraft(null);
      setConfirmKey('');
      const ord = await mobileFetch(`/api/orders?session_id=${sess.id}`, token, {}, apiUrl);
      setOrders(ord);
    } catch (e: any) {
      Alert.alert('Error', e.message);
    }
  }

  async function updateConsent(granted: boolean) {
    if (!selectedSessionId) return;
    try {
      const res = await mobileFetch(
        `/api/sessions/${selectedSessionId}/consent`,
        token,
        {
          method: 'POST',
          body: JSON.stringify({
            granted,
            method: granted ? 'mobile_waiter_prompt' : 'manual_fallback',
          }),
        },
        apiUrl
      );
      setConsentStatus(res.consent_status as ConsentStatus);
    } catch (e: any) {
      Alert.alert('Consent Error', e.message);
    }
  }

  async function extractOrder() {
    if (!selectedSessionId) return;
    try {
      const source = consentStatus === 'GRANTED' ? 'manual' : 'manual';
      const res = await mobileFetch(
        '/api/orders/extract',
        token,
        {
          method: 'POST',
          body: JSON.stringify({ session_id: selectedSessionId, transcript, language: 'auto', source }),
        },
        apiUrl
      );
      setDraft(res);
      setConfirmKey(makeSubmissionKey(selectedSessionId));
    } catch (e: any) {
      Alert.alert('Extraction Error', e.message);
    }
  }

  async function confirmOrder() {
    if (!selectedSessionId || !draft?.items?.length || submitting) return;
    const key = confirmKey || makeSubmissionKey(selectedSessionId);
    if (!confirmKey) setConfirmKey(key);
    setSubmitting(true);
    try {
      const res = await mobileFetch(
        '/api/orders/confirm',
        token,
        {
          method: 'POST',
          body: JSON.stringify({
            session_id: selectedSessionId,
            draft_id: draft.draft_id,
            idempotency_key: key,
            items: draft.items.map((it: any) => ({
              menu_item_id: it.menu_item_id,
              quantity: it.quantity,
              customizations: it.customizations,
              notes: it.notes || '',
            })),
          }),
        },
        apiUrl
      );
      setDraft(null);
      setConfirmKey('');
      if (!res.duplicate_prevented) {
        setOrders((prev) => [res.order, ...prev]);
      }
      Alert.alert('Sent to Kitchen', `${res.order.order_number} confirmed!`);
    } catch (e: any) {
      Alert.alert('Confirm Error', e.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar style="light" />
      <View style={styles.header}>
        <Text style={styles.brand}>NEUAURA Waiter</Text>
        <Text style={styles.tagline}>Every conversation. Connected.</Text>
      </View>

      <ScrollView contentContainerStyle={styles.body}>
        {!user ? (
          <View style={styles.card}>
            <Text style={styles.label}>Backend URL (Android Emulator: 10.0.2.2:8000)</Text>
            <TextInput style={styles.input} value={apiUrl} onChangeText={setApiUrl} />
            <TouchableOpacity style={styles.primaryBtn} onPress={demoSignIn}>
              <Text style={styles.btnText}>Demo Waiter Login</Text>
            </TouchableOpacity>
          </View>
        ) : (
          <>
            <View style={styles.card}>
              <Text style={styles.title}>{user.full_name}</Text>
              <TouchableOpacity style={styles.secondaryBtn} onPress={pairDevice}>
                <Text style={styles.secondaryText}>Pair Wearable NEU-001</Text>
              </TouchableOpacity>
            </View>

            <View style={styles.card}>
              <Text style={styles.title}>Select Table</Text>
              <View style={styles.grid}>
                {tables.slice(0, 6).map((t) => (
                  <TouchableOpacity key={t.id} style={styles.tableChip} onPress={() => openTable(t.id)}>
                    <Text style={styles.tableText}>Table {t.table_number}</Text>
                    <Text style={styles.subText}>{t.status}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            </View>

            {selectedSessionId && (
              <View style={styles.card}>
                <Text style={styles.title}>Recording Consent ({consentStatus})</Text>
                {consentStatus === 'PENDING' && (
                  <View style={styles.consentRow}>
                    <TouchableOpacity style={[styles.primaryBtn, { flex: 1 }]} onPress={() => updateConsent(true)}>
                      <Text style={styles.btnText}>Allow Recording</Text>
                    </TouchableOpacity>
                    <TouchableOpacity style={[styles.secondaryBtn, { flex: 1 }]} onPress={() => updateConsent(false)}>
                      <Text style={styles.secondaryText}>Manual Ordering</Text>
                    </TouchableOpacity>
                  </View>
                )}
                {consentStatus === 'GRANTED' && (
                  <TouchableOpacity style={styles.secondaryBtn} onPress={() => updateConsent(false)}>
                    <Text style={styles.secondaryText}>Withdraw Recording Consent</Text>
                  </TouchableOpacity>
                )}
                {consentStatus === 'REFUSED' && (
                  <Text style={styles.label}>Manual ordering mode active. Voice recording disabled.</Text>
                )}

                <Text style={styles.title}>Order Capture (Manual / Transcript)</Text>
                <TextInput
                  style={[styles.input, { minHeight: 68 }]}
                  multiline
                  value={transcript}
                  onChangeText={setTranscript}
                />
                <TouchableOpacity style={styles.primaryBtn} onPress={extractOrder}>
                  <Text style={styles.btnText}>Extract Order Draft</Text>
                </TouchableOpacity>

                {draft && draft.items?.length > 0 && (
                  <View style={styles.draftBox}>
                    {draft.items.map((it: any, idx: number) => (
                      <Text key={idx} style={styles.itemLine}>
                        {it.quantity}× {it.item_name}{' '}
                        {it.customizations?.length ? `(${it.customizations.join(', ')})` : ''} —{' '}
                        {formatINR(it.line_total_paise)}
                      </Text>
                    ))}
                    <Text style={styles.total}>Subtotal: {formatINR(draft.estimated_total_paise)}</Text>
                    <TouchableOpacity style={styles.primaryBtn} onPress={confirmOrder}>
                      <Text style={styles.btnText}>Confirm & Send to Kitchen</Text>
                    </TouchableOpacity>
                  </View>
                )}
              </View>
            )}

            {orders.length > 0 && (
              <View style={styles.card}>
                <Text style={styles.title}>Active Orders ({orders.length})</Text>
                {orders.map((o) => (
                  <Text key={o.id} style={styles.itemLine}>
                    {o.order_number} · {o.status} · {formatINR(o.subtotal_paise)}
                  </Text>
                ))}
              </View>
            )}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#F8FAFC' },
  header: { backgroundColor: '#16191D', padding: 16 },
  brand: { color: '#14B8A6', fontSize: 18, fontWeight: '700' },
  tagline: { color: '#94A3B8', fontSize: 12 },
  body: { padding: 16, gap: 12 },
  card: { backgroundColor: '#FFFFFF', borderRadius: 14, padding: 14, borderWidth: 1, borderColor: '#E2E8F0', gap: 10 },
  title: { fontSize: 15, fontWeight: '700', color: '#0F172A' },
  label: { fontSize: 12, color: '#475569' },
  input: { borderWidth: 1, borderColor: '#CBD5E1', borderRadius: 10, padding: 10, fontSize: 14 },
  primaryBtn: { backgroundColor: '#0F766E', padding: 13, borderRadius: 10, alignItems: 'center' },
  btnText: { color: '#FFFFFF', fontWeight: '700', fontSize: 14 },
  secondaryBtn: { borderWidth: 1, borderColor: '#0F766E', padding: 10, borderRadius: 10, alignItems: 'center' },
  secondaryText: { color: '#0F766E', fontWeight: '600', fontSize: 13 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  tableChip: { width: '31%', padding: 10, borderRadius: 10, backgroundColor: '#F1F5F9', alignItems: 'center' },
  tableText: { fontWeight: '700', fontSize: 13, color: '#0F172A' },
  subText: { fontSize: 10, color: '#475569' },
  draftBox: { paddingTop: 8, borderTopWidth: 1, borderTopColor: '#E2E8F0', gap: 6 },
  consentRow: { flexDirection: 'row', gap: 8 },
  itemLine: { fontSize: 13, color: '#0F172A' },
  total: { fontSize: 15, fontWeight: '700', color: '#0F766E', marginVertical: 4 },
});
