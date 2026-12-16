/** Betting Oracle footer (port of footer.py FOOTER_HTML). */

export function Footer() {
  return (
    <div className="bo-footer">
      <p className="powered">
        Powered by{" "}
        <a className="bo-link" href="https://www.betting-oracle.com" target="_blank" rel="noreferrer">
          Betting Oracle
        </a>
      </p>
      <p className="tagline">Sports Prediction Analytics</p>
      <a href="https://www.betting-oracle.com" target="_blank" rel="noreferrer">
        <img
          src="https://raw.githubusercontent.com/gmalbert/betting-oracle/main/data_files/logo.png"
          alt="Betting Oracle Logo"
        />
      </a>
    </div>
  );
}