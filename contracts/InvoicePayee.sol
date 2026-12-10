// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @title InvoicePayee — invoice payments with Confirmation of Payee on QDay Aevum Testnet
/// @notice One end-to-end stablecoin payment flow for Aevum Builder Challenge #1:
///         a payee creates an invoice for an exact tUSD8 amount bound to a
///         payee-name hash; the payer can only settle it by confirming that
///         name hash, for the exact amount, before expiry, exactly once.
///         Funds move payer -> payee directly via ERC-20 transferFrom;
///         this contract never custodies tokens.
interface IERC20 {
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
    function decimals() external view returns (uint8);
}

contract InvoicePayee {
    struct Invoice {
        address payee;
        uint256 amount;      // exact amount, in token base units (tUSD8: 6 decimals)
        uint64 expiry;       // unix seconds; payment after this reverts
        bytes32 nameHash;    // keccak256 of the payee's normalized display name
        bytes32 memoHash;    // keccak256 of the off-chain invoice document/memo
        bool paid;
        bool cancelled;
        address payer;
    }

    IERC20 public immutable token;
    uint256 public nextInvoiceId = 1;
    mapping(uint256 => Invoice) private _invoices;
    uint256 private _lock = 1;

    event InvoiceCreated(uint256 indexed id, address indexed payee, uint256 amount, uint64 expiry, bytes32 nameHash, bytes32 memoHash);
    event InvoicePaid(uint256 indexed id, address indexed payer, address indexed payee, uint256 amount);
    event InvoiceCancelled(uint256 indexed id, address indexed payee);

    error ZeroAmount();
    error ExpiryInPast();
    error EmptyNameHash();
    error InvoiceNotFound(uint256 id);
    error AlreadyPaid(uint256 id);
    error AlreadyCancelled(uint256 id);
    error InvoiceExpired(uint256 id);
    error PayeeNameMismatch(uint256 id);
    error NotPayee(uint256 id);
    error TransferFailed();
    error Reentrant();

    modifier nonReentrant() {
        if (_lock != 1) revert Reentrant();
        _lock = 2;
        _;
        _lock = 1;
    }

    /// @param token_ The tUSD8 ERC-20 on Aevum Testnet
    ///        (0x456569838f1d43009A91ebA4263147Afd7233483, 6 decimals).
    constructor(address token_) {
        require(token_ != address(0), "token=0");
        token = IERC20(token_);
    }

    /// @notice Create an invoice payable to msg.sender for an exact amount.
    /// @param amount Exact amount in token base units (1 tUSD8 = 1_000_000).
    /// @param expiry Unix timestamp after which payment reverts.
    /// @param nameHash keccak256(normalized payee name) — Confirmation of Payee.
    /// @param memoHash keccak256(off-chain invoice document), for auditability.
    function createInvoice(uint256 amount, uint64 expiry, bytes32 nameHash, bytes32 memoHash)
        external
        returns (uint256 id)
    {
        if (amount == 0) revert ZeroAmount();
        if (expiry <= block.timestamp) revert ExpiryInPast();
        if (nameHash == bytes32(0)) revert EmptyNameHash();
        id = nextInvoiceId++;
        _invoices[id] = Invoice({
            payee: msg.sender,
            amount: amount,
            expiry: expiry,
            nameHash: nameHash,
            memoHash: memoHash,
            paid: false,
            cancelled: false,
            payer: address(0)
        });
        emit InvoiceCreated(id, msg.sender, amount, expiry, nameHash, memoHash);
    }

    /// @notice Pay an invoice. The payer must confirm the payee name hash;
    ///         the exact invoiced amount is pulled via transferFrom
    ///         (payer must approve this contract first). No partial or
    ///         over-payment is possible, and each invoice settles once.
    function payInvoice(uint256 id, bytes32 expectedNameHash) external nonReentrant {
        Invoice storage inv = _invoices[id];
        if (inv.payee == address(0)) revert InvoiceNotFound(id);
        if (inv.paid) revert AlreadyPaid(id);
        if (inv.cancelled) revert AlreadyCancelled(id);
        if (block.timestamp > inv.expiry) revert InvoiceExpired(id);
        if (expectedNameHash != inv.nameHash) revert PayeeNameMismatch(id);
        // Checks-Effects-Interactions: mark paid before the external call.
        inv.paid = true;
        inv.payer = msg.sender;
        bool ok = token.transferFrom(msg.sender, inv.payee, inv.amount);
        if (!ok) revert TransferFailed();
        emit InvoicePaid(id, msg.sender, inv.payee, inv.amount);
    }

    /// @notice Cancel an unpaid invoice. Only its payee can cancel.
    function cancelInvoice(uint256 id) external {
        Invoice storage inv = _invoices[id];
        if (inv.payee == address(0)) revert InvoiceNotFound(id);
        if (msg.sender != inv.payee) revert NotPayee(id);
        if (inv.paid) revert AlreadyPaid(id);
        if (inv.cancelled) revert AlreadyCancelled(id);
        inv.cancelled = true;
        emit InvoiceCancelled(id, msg.sender);
    }

    function getInvoice(uint256 id) external view returns (Invoice memory) {
        if (_invoices[id].payee == address(0)) revert InvoiceNotFound(id);
        return _invoices[id];
    }

    /// @notice True if the invoice exists, is unpaid, uncancelled and unexpired.
    function isPayable(uint256 id) external view returns (bool) {
        Invoice storage inv = _invoices[id];
        return inv.payee != address(0) && !inv.paid && !inv.cancelled && block.timestamp <= inv.expiry;
    }
}
