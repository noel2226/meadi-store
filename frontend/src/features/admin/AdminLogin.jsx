import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import "./AdminLogin.css";

export default function AdminLogin() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(email, password);
      navigate("/adminmeadi");
    } catch (err) {
      setError(err.message || "Sign in failed. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="admin-login">
      <form
        className="admin-login-form"
        aria-labelledby="login-heading"
        onSubmit={handleSubmit}
      >
        <p className="admin-login-brand">Meadi Store</p>
        <h1 id="login-heading" className="admin-login-title">
          Administrator Login
        </h1>

        <div className="admin-login-field">
          <label htmlFor="admin-email" className="admin-login-label">
            Email
          </label>
          <input
            id="admin-email"
            className="admin-login-input"
            type="email"
            name="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            autoComplete="username"
          />
        </div>

        <div className="admin-login-field">
          <label htmlFor="admin-password" className="admin-login-label">
            Password
          </label>
          <input
            id="admin-password"
            className="admin-login-input"
            type="password"
            name="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            autoComplete="current-password"
          />
        </div>

        {error && (
          <p className="admin-login-error" role="alert">
            {error}
          </p>
        )}

        <button type="submit" className="admin-login-submit" disabled={loading}>
          {loading ? "Signing in..." : "Sign In"}
        </button>
      </form>
    </div>
  );
}
