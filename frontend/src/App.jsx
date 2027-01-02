import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import AdminDashboard from "./features/admin/AdminDashboard";
import Overview from "./features/admin/Overview";
import AdminLogin from "./features/admin/AdminLogin";
import Books from "./features/admin/Books";
import Inventory from "./features/admin/Inventory";
import Customers from "./features/admin/Customers";
import Orders from "./features/admin/Orders";
import Payments from "./features/admin/Payments";
import PaymentMethods from "./features/admin/PaymentMethods";
import Deliveries from "./features/admin/Deliveries";
import DeliveryProviders from "./features/admin/DeliveryProviders";
import NewsletterSubscribers from "./features/admin/NewsletterSubscribers";
import Storefront from "./features/storefront/Storefront";
import StorefrontLayout from "./features/storefront/StorefrontLayout";
import BookCatalog from "./features/storefront/BookCatalog";
import BookDetails from "./features/storefront/BookDetails";
import Categories from "./features/storefront/Categories";
import InformationPage from "./features/storefront/InformationPage";
import CustomerAuth from "./features/storefront/CustomerAuth";
import CustomerAccount from "./features/storefront/CustomerAccount";
import CartPage from "./features/cart/CartPage.jsx";
import CheckoutPage from "./features/cart/CheckoutPage.jsx";
import CustomerOrders from "./features/storefront/CustomerOrders.jsx";
import NewsletterConfirm from "./features/storefront/NewsletterConfirm.jsx";
import NewsletterUnsubscribe from "./features/storefront/NewsletterUnsubscribe.jsx";
import { useCustomer } from "./features/storefront/CustomerContext";
import { BilingualCopy } from "./features/storefront/BilingualText";
import { useLocation } from "react-router-dom";

function SessionLoading() {
  return <p role="status">Checking your session…</p>;
}

function RequireAuth({ children }) {
  const { authenticated, checking } = useAuth();
  if (checking) return <SessionLoading />;
  return authenticated ? children : <Navigate to="/adminmeadi/login" replace />;
}

function GuestOnly({ children }) {
  const { authenticated, checking } = useAuth();
  if (checking) return <SessionLoading />;
  return authenticated ? <Navigate to="/adminmeadi" replace /> : children;
}

function RequireCustomer({ children }) {
  const { customer, checking, sessionError, retrySession } = useCustomer();
  const location = useLocation();
  if (checking) return <BilingualCopy as="p" role="status" section="customer" id="loading" />;
  if (sessionError) return <div role="alert" className="store-message"><BilingualCopy section="customer" id="sessionUnavailable" />
    <button type="button" onClick={retrySession}><BilingualCopy section="customer" id="retry" /></button></div>;
  return customer ? children : <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
}

export function AppRoutes() {
  return (
      <Routes>
        <Route element={<StorefrontLayout />}>
          <Route path="/" element={<Storefront />} />
          <Route path="/books" element={<BookCatalog />} />
          <Route path="/books/:slug" element={<BookDetails />} />
          <Route path="/categories" element={<Categories />} />
          <Route path="/about" element={<InformationPage page="about" />} />
          <Route path="/contact" element={<InformationPage page="contact" />} />
          <Route path="/faq" element={<InformationPage page="faq" />} />
          <Route path="/privacy" element={<InformationPage page="privacy" />} />
          <Route path="/terms" element={<InformationPage page="terms" />} />
          <Route path="/newsletter/confirm" element={<NewsletterConfirm />} />
          <Route path="/newsletter/unsubscribe" element={<NewsletterUnsubscribe />} />
          <Route path="/login" element={<CustomerAuth mode="login" />} />
          <Route path="/register" element={<CustomerAuth mode="register" />} />
          <Route path="/verify-email" element={<CustomerAuth mode="verify" />} />
          <Route path="/forgot-password" element={<CustomerAuth mode="forgot" />} />
          <Route path="/reset-password" element={<CustomerAuth mode="reset" />} />
          <Route path="/account" element={<RequireCustomer><CustomerAccount /></RequireCustomer>} />
          <Route path="/account/profile" element={<RequireCustomer><CustomerAccount mode="profile" /></RequireCustomer>} />
          <Route path="/account/addresses" element={<RequireCustomer><CustomerAccount mode="addresses" /></RequireCustomer>} />
          <Route path="/account/orders" element={<RequireCustomer><CustomerOrders /></RequireCustomer>} />
          <Route path="/cart" element={<CartPage />} />
          <Route path="/checkout" element={<RequireCustomer><CheckoutPage /></RequireCustomer>} />
          <Route path="/account/orders/:orderNumber" element={<RequireCustomer><CustomerOrders /></RequireCustomer>} />
        </Route>
        <Route
          path="/adminmeadi"
          element={
            <RequireAuth>
              <AdminDashboard />
            </RequireAuth>
          }
        >
          <Route index element={<Overview />} />
          <Route path="books" element={<Books />} />
          <Route path="inventory" element={<Inventory />} />
          <Route path="customers" element={<Customers />} />
          <Route path="newsletter" element={<NewsletterSubscribers />} />
          <Route path="orders" element={<Orders />} />
          <Route path="orders/:orderId" element={<Orders />} />
          <Route path="payments" element={<Payments />} />
          <Route path="payments/:paymentId" element={<Payments />} />
          <Route path="payment-methods" element={<PaymentMethods />} />
          <Route path="deliveries" element={<Deliveries />} />
          <Route path="deliveries/:deliveryId" element={<Deliveries />} />
          <Route path="delivery-providers" element={<DeliveryProviders />} />
        </Route>
        <Route
          path="/adminmeadi/login"
          element={
            <GuestOnly>
              <AdminLogin />
            </GuestOnly>
          }
        />
      </Routes>
  );
}

export default function App() {
  return <BrowserRouter><AppRoutes /></BrowserRouter>;
}
