export type UserRole =
  | 'platform_admin'
  | 'restaurant_owner'
  | 'restaurant_manager'
  | 'waiter'
  | 'kitchen_staff'
  | 'cashier'
  | 'customer_feedback';

export type TableStatus =
  | 'AVAILABLE'
  | 'RESERVED'
  | 'OCCUPIED'
  | 'ORDERING'
  | 'PREPARING'
  | 'SERVING'
  | 'BILL_REQUESTED'
  | 'PAYMENT_PENDING'
  | 'CLEANING';

export type OrderStatus =
  | 'NEW'
  | 'ACCEPTED'
  | 'PREPARING'
  | 'READY'
  | 'SERVED'
  | 'REJECTED'
  | 'CANCELLED';

export type ConsentStatus = 'PENDING' | 'GRANTED' | 'REFUSED';

export type ConversationIntent =
  | 'PLACE_ORDER'
  | 'ADD_ITEM'
  | 'REMOVE_ITEM'
  | 'MODIFY_ITEM'
  | 'CANCEL_ITEM'
  | 'CONFIRM_ORDER'
  | 'ASK_CONFIRMATION'
  | 'ASK_MENU'
  | 'REQUEST_SERVICE'
  | 'REQUEST_BILL'
  | 'PROVIDE_FEEDBACK'
  | 'GENERAL_QUESTION'
  | 'UNKNOWN';

export type BillStatus =
  | 'DRAFT'
  | 'GENERATED'
  | 'PAYMENT_PENDING'
  | 'PARTIALLY_PAID'
  | 'PAID'
  | 'CANCELLED'
  | 'REFUNDED';

export type PaymentMethod = 'CASH' | 'UPI' | 'CARD';

export type WearableLedState =
  | 'GREEN'
  | 'BLUE'
  | 'BLINKING_BLUE'
  | 'YELLOW'
  | 'PURPLE'
  | 'RED'
  | 'WHITE'
  | 'OFF';

export type VibrationPattern =
  | 'ONE_SHORT'
  | 'TWO_SHORT'
  | 'ONE_LONG'
  | 'THREE_SHORT';

export const SUPPORTED_LANGUAGES = [
  { code: 'en', label: 'English', nativeLabel: 'English' },
  { code: 'te', label: 'Telugu', nativeLabel: 'తెలుగు' },
  { code: 'hi', label: 'Hindi', nativeLabel: 'हिन्दी' },
  { code: 'te-en', label: 'Telugu + English (Mixed)', nativeLabel: 'తెలుగు + English' },
  { code: 'hi-en', label: 'Hindi + English (Mixed)', nativeLabel: 'हिन्दी + English' },
] as const;

export function formatINR(paise: number): string {
  const rupees = paise / 100;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: paise % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(rupees);
}
