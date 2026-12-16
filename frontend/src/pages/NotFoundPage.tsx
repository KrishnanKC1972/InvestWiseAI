import { Link } from "react-router-dom";
import { Compass } from "lucide-react";

export default function NotFoundPage() {
  return (
    <div className="not-found">
      <Compass size={38} />
      <span className="eyebrow">404</span>
      <h1>This page is outside the evidence trail.</h1>
      <p>The route does not exist. Return to the portfolio command centre.</p>
        <Link className="button primary" to="/dashboard">Back to Equity Portfolio</Link>
    </div>
  );
}
