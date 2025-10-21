import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Menu, X, LayoutDashboard, Package, BarChart3, FileText, Shield, User, Clock, LogOut, Home } from 'lucide-react';

const MobileNav = ({ user, logout, currentPath }) => {
  const [isOpen, setIsOpen] = useState(false);
  const navigate = useNavigate();

  const toggleMenu = () => setIsOpen(!isOpen);

  const handleNavigation = (path) => {
    navigate(path);
    setIsOpen(false);
  };

  const handleLogout = () => {
    logout();
    setIsOpen(false);
  };

  return (
    <>
      {/* Mobile Header */}
      <div className="mobile-nav-header">
        <div className="mobile-nav-brand">
          <Package size={24} />
          <span>Coil Packing</span>
        </div>
        <button onClick={toggleMenu} className="mobile-menu-toggle">
          {isOpen ? <X size={24} /> : <Menu size={24} />}
        </button>
      </div>

      {/* Mobile Menu Overlay */}
      {isOpen && (
        <div className="mobile-nav-overlay" onClick={toggleMenu}>
          <div className="mobile-nav-menu" onClick={(e) => e.stopPropagation()}>
            {/* User Info */}
            <div className="mobile-nav-user">
              <div className="mobile-nav-avatar">
                {user?.full_name?.charAt(0) || 'U'}
              </div>
              <div>
                <div className="mobile-nav-user-name">{user?.full_name}</div>
                <div className="mobile-nav-user-role">{user?.role}</div>
              </div>
            </div>

            {/* Navigation Links */}
            <nav className="mobile-nav-links">
              <button onClick={() => handleNavigation('/')} className="mobile-nav-link">
                <LayoutDashboard size={20} />
                <span>Dashboard</span>
              </button>

              {(user?.role === 'PLANNER' || user?.role === 'ADMIN' || user?.role === 'SUPERVISOR') && (
                <button onClick={() => handleNavigation('/work-orders')} className="mobile-nav-link">
                  <Package size={20} />
                  <span>Work Orders</span>
                </button>
              )}

              <button onClick={() => handleNavigation('/reports')} className="mobile-nav-link">
                <FileText size={20} />
                <span>Reports</span>
              </button>

              {user?.role === 'ADMIN' && (
                <>
                  <button onClick={() => handleNavigation('/user-administration')} className="mobile-nav-link">
                    <Shield size={20} />
                    <span>User Admin</span>
                  </button>
                  <button onClick={() => handleNavigation('/shift-settings')} className="mobile-nav-link">
                    <Clock size={20} />
                    <span>Shift Settings</span>
                  </button>
                </>
              )}

              <button onClick={() => handleNavigation('/profile')} className="mobile-nav-link">
                <User size={20} />
                <span>Profile</span>
              </button>
            </nav>

            {/* Logout Button */}
            <button onClick={handleLogout} className="mobile-nav-logout">
              <LogOut size={20} />
              <span>Logout</span>
            </button>
          </div>
        </div>
      )}
    </>
  );
};

export default MobileNav;
