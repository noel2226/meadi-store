import { Outlet } from "react-router-dom";
import StoreHeader from "./StoreHeader.jsx";
import StoreFooter from "./StoreFooter.jsx";
import { storeConfig } from "./storeConfig.js";
import BilingualText from "./BilingualText.jsx";
import "./Storefront.css";
import { CustomerProvider } from "./CustomerContext.jsx";
import { CartProvider } from "../cart/CartContext.jsx";

export default function StorefrontLayout() {
  return <CustomerProvider><CartProvider><div className="storefront" lang="en" dir="ltr">
    {storeConfig.announcement.en && <div className="store-announcement"><BilingualText ti={storeConfig.announcement.ti} en={storeConfig.announcement.en} /></div>}
    <StoreHeader />
    <main id="store-main"><Outlet /></main>
    <StoreFooter />
  </div></CartProvider></CustomerProvider>;
}
