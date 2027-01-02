export const CUSTOMER_PASSWORD_MIN_LENGTH = 8;
export const PASSWORD_MAX_LENGTH = 128;

export function isValidCustomerPassword(value) {
  const length = Array.from(value).length;
  return length >= CUSTOMER_PASSWORD_MIN_LENGTH && length <= PASSWORD_MAX_LENGTH;
}
